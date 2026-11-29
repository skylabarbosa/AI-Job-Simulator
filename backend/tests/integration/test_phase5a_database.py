import hashlib
import ipaddress
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import pytest
from fastapi.testclient import TestClient

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
    get_current_user,
)
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.services import project_manager_service
from main import create_app


LOCAL_DATABASE_URL = (
    "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
)
PLAN_TABLES = (
    "project_plans",
    "project_plan_modules",
    "project_plan_tasks",
    "project_plan_dependencies",
    "project_plan_deliverables",
    "project_plan_deliverable_tasks",
    "project_plan_acceptance_criteria",
    "project_plan_requirements",
    "project_plan_requirement_coverage",
    "project_plan_validation_findings",
)


def _docker_output(arguments, *, input=None):
    result = subprocess.run(
        ["docker", *arguments],
        input=input,
        capture_output=True,
    )
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Local Supabase database setup failed: {detail}")
    return result.stdout


@pytest.fixture(scope="session")
def local_database_url():
    database_url = os.environ.get("SUPABASE_DB_URL", LOCAL_DATABASE_URL)
    hostname = urlsplit(database_url).hostname
    try:
        is_loopback = ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        pytest.fail("Database tests are restricted to loopback Supabase URLs")
    try:
        with psycopg.connect(database_url, connect_timeout=2) as connection:
            function_exists = connection.execute(
                """
                select to_regprocedure(
                  'public.persist_project_plan(uuid,uuid,text,text,integer,text,text,jsonb,integer,integer,jsonb)'
                )
                """
            ).fetchone()[0]
    except psycopg.OperationalError as error:
        pytest.skip(
            "BLOCKED: isolated local Supabase database is unavailable: "
            f"{error}"
        )
    if function_exists is None:
        pytest.fail(
            "Local database is reachable but the repository migrations are not applied"
        )

    source_details = conninfo_to_dict(database_url)
    source_database = source_details.get("dbname", "postgres")
    port = str(source_details.get("port") or 5432)
    try:
        containers = _docker_output(
            ["ps", "--format", "{{.ID}}\t{{.Names}}\t{{.Ports}}"]
        ).decode("utf-8", errors="replace").splitlines()
    except FileNotFoundError as error:
        pytest.skip(
            f"BLOCKED: Docker is required for disposable database tests: {error}"
        )
    except RuntimeError as error:
        pytest.skip(f"BLOCKED: local Supabase Docker is unavailable: {error}")

    matching_containers = [
        row.split("\t", 2)[0]
        for row in containers
        if len(row.split("\t", 2)) == 3
        and row.split("\t", 2)[1].startswith("supabase_db_")
        and re.search(rf":{re.escape(port)}->", row.split("\t", 2)[2])
    ]
    if len(matching_containers) != 1:
        pytest.skip(
            "BLOCKED: could not uniquely identify the local Supabase database "
            f"container on port {port}"
        )

    test_database = f"phase5a_test_{uuid4().hex}"
    maintenance_url = make_conninfo(database_url, dbname="postgres")
    database_created = False
    try:
        with psycopg.connect(maintenance_url, autocommit=True) as connection:
            connection.execute(
                sql.SQL("create database {} template template0").format(
                    sql.Identifier(test_database)
                )
            )
        database_created = True

        container = matching_containers[0]
        schema_dump = _docker_output(
            [
                "exec",
                container,
                "pg_dump",
                "-U",
                "postgres",
                "--schema-only",
                "--no-owner",
                "--dbname",
                source_database,
            ]
        )
        _docker_output(
            [
                "exec",
                "-i",
                container,
                "psql",
                "-U",
                "supabase_admin",
                "-d",
                test_database,
                "-v",
                "ON_ERROR_STOP=1",
            ],
            input=schema_dump,
        )
        migrations = (
            (
                "20261202000000_phase5b_project_plan_generation.sql",
                "select to_regclass('public.project_plan_generation_runs') is not null",
            ),
            (
                "20261203000000_phase6_project_blueprints.sql",
                "select to_regclass('public.project_blueprint_versions') is not null",
            ),
            (
                "20261204000000_phase7_blueprint_review_publication.sql",
                "select to_regclass('public.blueprint_publications') is not null",
            ),
            (
                "20261205000000_phase8_published_blueprint_runtime.sql",
                """
                select to_regprocedure(
                  'public.materialize_published_project_blueprint(uuid,uuid)'
                ) is not null
                """,
            ),
            (
                "20261209000000_phase2a_project_manager_conversations.sql",
                "select to_regclass('public.project_manager_conversations') is not null",
            ),
            (
                "20261210000000_phase2c_project_manager_exchanges.sql",
                """
                select to_regprocedure(
                  'public.save_project_manager_exchange(uuid,uuid,uuid,text,text,jsonb)'
                ) is null
                and to_regprocedure(
                  'public.save_project_manager_exchange(uuid,uuid,uuid,uuid,text,text,jsonb)'
                ) is not null
                """,
            ),
            (
                "20261211000000_security_release_chat_corrections.sql",
                """
                select to_regprocedure(
                  'public.save_project_manager_exchange(uuid,uuid,uuid,uuid,text,text,jsonb)'
                ) is not null
                """,
            ),
        )
        test_database_url = make_conninfo(database_url, dbname=test_database)
        migrations_directory = (
            Path(__file__).resolve().parents[3] / "supabase" / "migrations"
        )
        for migration_name, marker_query in migrations:
            with psycopg.connect(test_database_url) as connection:
                migration_applied = connection.execute(marker_query).fetchone()[0]
            if migration_applied:
                continue
            _docker_output(
                [
                    "exec",
                    "-i",
                    container,
                    "psql",
                    "-U",
                    "supabase_admin",
                    "-d",
                    test_database,
                    "-v",
                    "ON_ERROR_STOP=1",
                ],
                input=(migrations_directory / migration_name).read_bytes(),
            )
        _docker_output(
            [
                "exec",
                container,
                "psql",
                "-U",
                "supabase_admin",
                "-d",
                test_database,
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "alter table public.blueprint_lifecycle_events owner to postgres",
            ]
        )
        # Local test connections use postgres, which does not own the restored objects.
        _docker_output(
            [
                "exec",
                container,
                "psql",
                "-U",
                "supabase_admin",
                "-d",
                test_database,
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                """
                grant all on schema public, auth to postgres;
                grant all on all tables in schema public, auth to postgres;
                grant all on all sequences in schema public, auth to postgres;
                grant all on all functions in schema public, auth to postgres;
                """,
            ]
        )
        yield make_conninfo(database_url, dbname=test_database)
    finally:
        if database_created:
            with psycopg.connect(maintenance_url, autocommit=True) as connection:
                connection.execute(
                    sql.SQL("drop database {} with (force)").format(
                        sql.Identifier(test_database)
                    )
                )


def _insert_user(connection, user_id, role="business"):
    connection.execute(
        """
        insert into auth.users (
          id, aud, role, email, encrypted_password, email_confirmed_at,
          raw_app_meta_data, raw_user_meta_data, created_at, updated_at
        ) values (
          %s, 'authenticated', 'authenticated', %s, '', clock_timestamp(),
          '{"provider":"email","providers":["email"]}',
          %s::jsonb, clock_timestamp(), clock_timestamp()
        )
        """,
        (user_id, f"{user_id}@phase5a.test", json.dumps({"role": role})),
    )


def _as_authenticated_user(database_url, actor_id, statement, params):
    with psycopg.connect(database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(actor_id),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        result = connection.execute(statement, params).fetchone()[0]
        connection.commit()
        return result


def test_project_manager_conversation_database_ownership_rls(local_database_url):
    owner_id, learner_id, other_learner_id = uuid4(), uuid4(), uuid4()
    project_id, blueprint_id, release_id = uuid4(), uuid4(), uuid4()
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, owner_id, "business")
        _insert_user(connection, learner_id, "learner")
        _insert_user(connection, other_learner_id, "learner")
        connection.execute(
            """
            insert into public.projects (id, name, slug, created_by, status)
            values (%s, 'Conversation RLS project', %s, %s, 'active')
            """,
            (project_id, f"pm-conversation-{project_id}", owner_id),
        )
        connection.execute(
            """
            insert into public.project_blueprints (
              id, project_id, version, status, blueprint_json
            ) values (%s, %s, 1, 'approved', '{}'::jsonb)
            """,
            (blueprint_id, project_id),
        )
        connection.execute(
            """
            insert into public.project_releases (
              id, project_id, blueprint_id, status, published_at
            ) values (%s, %s, %s, 'published', timezone('utc', now()))
            """,
            (release_id, project_id, blueprint_id),
        )
        connection.execute(
            "update public.projects set published_release_id = %s where id = %s",
            (release_id, project_id),
        )

    with psycopg.connect(local_database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(learner_id),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        conversation_id = connection.execute(
            """
            insert into public.project_manager_conversations (project_id, learner_id)
            values (%s, %s) returning id
            """,
            (project_id, learner_id),
        ).fetchone()[0]
        connection.commit()

    with psycopg.connect(local_database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(learner_id),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        with pytest.raises(psycopg.Error) as error:
            connection.execute(
                """
                insert into public.project_manager_messages (
                  conversation_id, learner_id, sender_id, sender_role, content
                ) values (%s, %s, %s, 'learner', 'Direct learner write')
                """,
                (conversation_id, learner_id, learner_id),
            )
        assert error.value.sqlstate == "42501"
        connection.rollback()

    with psycopg.connect(local_database_url) as connection:
        saved = connection.execute(
            """
            select c.title,
                   (select count(*) from public.project_manager_messages m
                     where m.conversation_id = c.id)
              from public.project_manager_conversations c
             where c.id = %s
            """,
            (conversation_id,),
        ).fetchone()
    assert saved == ("New conversation", 0)

    with psycopg.connect(local_database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(other_learner_id),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        visible_count = connection.execute(
            "select count(*) from public.project_manager_conversations where id = %s",
            (conversation_id,),
        ).fetchone()[0]
        assert visible_count == 0
        with pytest.raises(psycopg.Error) as error:
            connection.execute(
                """
                insert into public.project_manager_messages (
                  conversation_id, learner_id, sender_id, sender_role, content
                ) values (%s, %s, %s, 'learner', 'Unauthorized follow-up')
                """,
                (conversation_id, other_learner_id, other_learner_id),
            )
        assert error.value.sqlstate == "42501"
        connection.rollback()


class _DatabaseQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.columns = "*"
        self.filters = []
        self.ordering = []
        self.row_limit = None
        self.single = False
        self.operation = "select"
        self.payload = None

    def select(self, columns="*"):
        self.columns = columns
        return self

    def eq(self, field, value):
        self.filters.append(("eq", field, value))
        return self

    def in_(self, field, values):
        self.filters.append(("in", field, list(values)))
        return self

    def is_(self, field, value):
        self.filters.append(("is", field, value))
        return self

    def order(self, field, *, desc=False):
        self.ordering.append((field, desc))
        return self

    def limit(self, value):
        self.row_limit = value
        return self

    def maybe_single(self):
        self.single = True
        return self

    def insert(self, payload):
        self.operation = "insert"
        self.payload = payload
        return self

    def update(self, payload):
        self.operation = "update"
        self.payload = payload
        return self

    def _value(self, field, value):
        if isinstance(value, (dict, list)):
            return Jsonb(value)
        if field.endswith("_at") and isinstance(value, str):
            return datetime.fromisoformat(value)
        return value

    def execute(self):
        table = sql.Identifier(self.table_name)
        params = []
        if self.operation == "insert":
            fields = list(self.payload)
            statement = sql.SQL("insert into public.{} ({}) values ({}) returning *").format(
                table,
                sql.SQL(", ").join(sql.Identifier(field) for field in fields),
                sql.SQL(", ").join(sql.Placeholder() for _ in fields),
            )
            params.extend(self._value(field, self.payload[field]) for field in fields)
        elif self.operation == "update":
            assignments = [
                sql.SQL("{} = {}").format(sql.Identifier(field), sql.Placeholder())
                for field in self.payload
            ]
            statement = sql.SQL("update public.{} set {}").format(
                table, sql.SQL(", ").join(assignments)
            )
            params.extend(self._value(field, value) for field, value in self.payload.items())
            statement += self._where()
            params.extend(self._filter_params())
            statement += sql.SQL(" returning *")
        else:
            columns = (
                sql.SQL("*")
                if self.columns.strip() == "*"
                else sql.SQL(", ").join(
                    sql.Identifier(column.strip())
                    for column in self.columns.split(",")
                )
            )
            statement = sql.SQL("select {} from public.{}").format(columns, table)
            statement += self._where()
            params.extend(self._filter_params())
            if self.ordering:
                statement += sql.SQL(" order by ") + sql.SQL(", ").join(
                    sql.SQL("{} {}").format(
                        sql.Identifier(field),
                        sql.SQL("desc" if desc else "asc"),
                    )
                    for field, desc in self.ordering
                )
            if self.row_limit is not None:
                statement += sql.SQL(" limit {}").format(sql.Literal(self.row_limit))

        with psycopg.connect(self.client.database_url, row_factory=dict_row) as connection:
            connection.execute("begin")
            connection.execute(
                sql.SQL("set local role {}").format(sql.Identifier(self.client.role))
            )
            connection.execute(
                "select set_config('request.jwt.claim.sub', %s, true)",
                (str(self.client.user_id),),
            )
            connection.execute(
                "select set_config('request.jwt.claim.role', %s, true)",
                (self.client.role,),
            )
            rows = connection.execute(statement, params).fetchall()
            connection.commit()
        data = rows[0] if self.single and rows else (None if self.single else rows)
        return type("DatabaseResponse", (), {"data": data})()

    def _where(self):
        clauses = []
        for operation, field, value in self.filters:
            identifier = sql.Identifier(field)
            if operation == "eq":
                clauses.append(sql.SQL("{}::text = {}").format(identifier, sql.Placeholder()))
            elif operation == "in":
                if value:
                    placeholders = sql.SQL(", ").join(sql.Placeholder() for _ in value)
                    clauses.append(
                        sql.SQL("{}::text in ({})").format(identifier, placeholders)
                    )
                else:
                    clauses.append(sql.SQL("false"))
            elif value == "null":
                clauses.append(sql.SQL("{} is null").format(identifier))
            else:
                clauses.append(sql.SQL("{} is not null").format(identifier))
        return (
            sql.SQL(" where ") + sql.SQL(" and ").join(clauses)
            if clauses
            else sql.SQL("")
        )

    def _filter_params(self):
        params = []
        for operation, _field, value in self.filters:
            if operation == "eq":
                params.append(str(value))
            elif operation == "in":
                params.extend(str(item) for item in value)
        return params


class _DatabaseRpc:
    def __init__(self, client, function_name, arguments):
        self.client = client
        self.function_name = function_name
        self.arguments = arguments

    def execute(self):
        argument_values = list(self.arguments.values())
        arguments = sql.SQL(", ").join(sql.Placeholder() for _ in argument_values)
        statement = sql.SQL("select * from public.{}({})").format(
            sql.Identifier(self.function_name), arguments
        )
        with psycopg.connect(self.client.database_url, row_factory=dict_row) as connection:
            connection.execute("begin")
            connection.execute(
                sql.SQL("set local role {}").format(sql.Identifier(self.client.role))
            )
            connection.execute(
                "select set_config('request.jwt.claim.sub', %s, true)",
                (str(self.client.user_id),),
            )
            connection.execute(
                "select set_config('request.jwt.claim.role', %s, true)",
                (self.client.role,),
            )
            rows = connection.execute(statement, argument_values).fetchall()
            connection.commit()
        values = [next(iter(row.values())) for row in rows]
        data = values[0] if len(values) == 1 and not self.function_name.startswith("list_") else values
        return type("DatabaseResponse", (), {"data": data})()


class _AuthenticatedDatabaseClient:
    def __init__(self, database_url, user_id, *, role="authenticated"):
        self.database_url = database_url
        self.user_id = user_id
        self.role = role

    def table(self, table_name):
        return _DatabaseQuery(self, table_name)

    def rpc(self, function_name, arguments=None):
        return _DatabaseRpc(self, function_name, arguments or {})


def _insert_analysis(connection, source, evidence_hash):
    analysis_id = uuid4()
    connection.execute(
        """
        insert into public.requirement_analysis_runs (
          id, extraction_run_id, submission_id, submission_version_id,
          project_id, requested_by, analysis_mode, evidence_hash,
          analysis_status, prompt_version
        ) values (%s, %s, %s, %s, %s, %s, 'reanalysis', %s, 'processing', 'db-test')
        """,
        (
            analysis_id,
            source["extraction_id"],
            source["submission_id"],
            source["version_id"],
            source["project_id"],
            source["owner_id"],
            evidence_hash,
        ),
    )
    manifest_id = uuid4()
    connection.execute(
        """
        insert into public.requirement_analysis_evidence_manifests (
          id, analysis_run_id, response_ids, responses, evidence_hash
        ) values (%s, %s, '[]'::jsonb, '[]'::jsonb, %s)
        """,
        (manifest_id, analysis_id, evidence_hash),
    )
    connection.execute(
        """
        update public.requirement_analysis_runs
           set analysis_status = 'completed',
               completed_at = clock_timestamp()
         where id = %s
        """,
        (analysis_id,),
    )
    return analysis_id


def _create_source(database_url):
    source = {
        "owner_id": uuid4(),
        "project_id": uuid4(),
        "submission_id": uuid4(),
        "version_id": uuid4(),
        "extraction_id": uuid4(),
        "analysis_id": uuid4(),
        "evidence_hash": hashlib.sha256(uuid4().bytes).hexdigest(),
        "content_hash": hashlib.sha256(uuid4().bytes).hexdigest(),
    }
    with psycopg.connect(database_url) as connection:
        _insert_user(connection, source["owner_id"])
        connection.execute(
            """
            insert into public.projects (id, name, slug, created_by)
            values (%s, 'Phase 5A DB test', %s, %s)
            """,
            (source["project_id"], f"phase5a-{source['project_id']}", source["owner_id"]),
        )
        connection.execute(
            """
            insert into public.client_submissions (
              id, project_id, status, created_by
            ) values (%s, %s, 'submitted', %s)
            """,
            (source["submission_id"], source["project_id"], source["owner_id"]),
        )
        connection.execute(
            """
            insert into public.client_submission_versions (
              id, submission_id, project_id, version, raw_submission,
              structured_payload, domain_key, content_hash,
              content_hash_format, created_by, submitted_at
            ) values (
              %s, %s, %s, 1, 'db test', '{}'::jsonb, 'test', %s,
              'source_submission_v1', %s, clock_timestamp()
            )
            """,
            (
                source["version_id"],
                source["submission_id"],
                source["project_id"],
                source["content_hash"],
                source["owner_id"],
            ),
        )
        connection.execute(
            """
            insert into public.client_submission_extractions (
              id, submission_id, submission_version_id, project_id,
              requested_by, extraction_status, output_json, prompt_version,
              completed_at
            ) values (
              %s, %s, %s, %s, %s, 'completed',
              '{"functional_requirements":[],"non_functional_requirements":[]}'::jsonb,
              'db-test', clock_timestamp()
            )
            """,
            (
                source["extraction_id"],
                source["submission_id"],
                source["version_id"],
                source["project_id"],
                source["owner_id"],
            ),
        )
        source["analysis_id"] = _insert_analysis(
            connection, source, source["evidence_hash"]
        )
        source["manifest_id"] = connection.execute(
            """
            select id
              from public.requirement_analysis_evidence_manifests
             where analysis_run_id = %s
            """,
            (source["analysis_id"],),
        ).fetchone()[0]
    return source


def _cleanup_source(database_url, source):
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "delete from public.project_blueprint_versions where project_id = %s",
            (source["project_id"],),
        )
        connection.execute(
            "delete from public.project_plan_generation_runs where project_id = %s",
            (source["project_id"],),
        )
        connection.execute(
            "delete from public.project_plans where project_id = %s",
            (source["project_id"],),
        )
        connection.execute(
            """
            delete from public.requirement_analysis_status_history
             where analysis_run_id in (
               select id from public.requirement_analysis_runs where project_id = %s
             )
            """,
            (source["project_id"],),
        )
        connection.execute(
            """
            delete from public.requirement_clarification_responses
             where analysis_run_id in (
               select id from public.requirement_analysis_runs where project_id = %s
             )
            """,
            (source["project_id"],),
        )
        connection.execute(
            """
            delete from public.requirement_clarification_questions
             where analysis_run_id in (
               select id from public.requirement_analysis_runs where project_id = %s
             )
            """,
            (source["project_id"],),
        )
        connection.execute(
            """
            delete from public.requirement_analysis_findings
             where analysis_run_id in (
               select id from public.requirement_analysis_runs where project_id = %s
             )
            """,
            (source["project_id"],),
        )
        connection.execute(
            """
            delete from public.requirement_analysis_evidence_manifests
             where analysis_run_id in (
               select id from public.requirement_analysis_runs where project_id = %s
             )
            """,
            (source["project_id"],),
        )
        connection.execute(
            "delete from public.requirement_analysis_runs where project_id = %s",
            (source["project_id"],),
        )
        connection.execute(
            "delete from public.client_submission_extractions where project_id = %s",
            (source["project_id"],),
        )
        # Submitted versions and their parent records are removed when this test DB is dropped.


@pytest.fixture
def source(local_database_url):
    test_source = _create_source(local_database_url)
    extra_user_ids = []
    test_source["extra_user_ids"] = extra_user_ids
    yield test_source


def _bundle():
    module_id = uuid4()
    task_id = uuid4()
    deliverable_id = uuid4()
    return {
        "modules": [{
            "id": str(module_id),
            "project_id": "unused-by-rpc",
            "name": "Forecasting",
            "description": "Forecasting module",
            "objective": "Forecast demand",
            "requirement_ids": ["REQ-A"],
            "expected_outputs": ["Forecast report"],
            "position": 0,
        }],
        "tasks": [{
            "id": str(task_id),
            "project_id": "unused-by-rpc",
            "module_id": str(module_id),
            "title": "Build forecast",
            "description": "Build the forecast.",
            "objective": "Forecast demand.",
            "task_type": "functional",
            "requirement_ids": ["REQ-A"],
            "required_skills": [],
            "technologies": [],
            "tools": [],
            "expected_output": "A forecast report",
            "complexity": "medium",
            "initial_status": "planned",
            "supporting_justification": None,
            "position": 0,
        }],
        "dependencies": [],
        "deliverables": [{
            "id": str(deliverable_id),
            "project_id": "unused-by-rpc",
            "description": "Forecast report",
            "format_type": "report",
            "requirement_ids": ["REQ-A"],
        }],
        "deliverable_tasks": [{
            "project_id": "unused-by-rpc",
            "deliverable_id": str(deliverable_id),
            "task_id": str(task_id),
        }],
        "acceptance_criteria": [{
            "id": str(uuid4()),
            "project_id": "unused-by-rpc",
            "description": "The report contains a forecast.",
            "task_id": str(task_id),
            "deliverable_id": None,
            "validation_metadata": {},
        }],
        "requirements": [{
            "project_id": "unused-by-rpc",
            "requirement_id": "REQ-A",
            "provenance": "client_stated",
            "extraction_status": "extracted",
            "lifecycle_status": "eligible",
            "eligibility_reason": "eligible",
            "eligible": True,
            "description": "The system forecasts demand.",
            "category": "functional",
            "source_references": ["field:business_objectives.primary_objectives.0"],
        }],
        "requirement_coverage": [{
            "project_id": "unused-by-rpc",
            "requirement_id": "REQ-A",
            "status": "covered",
            "module_ids": [str(module_id)],
            "task_ids": [str(task_id)],
        }],
        "findings": [],
    }


def _persist(
    database_url,
    source,
    idempotency_key,
    bundle,
    *,
    actor_id=None,
    request_hash=None,
    lifecycle_status="validated",
    validation_summary='{"valid":true}',
    plan_version=1,
    blocking_findings_count=0,
    warning_count=0,
):
    request_hash = request_hash or hashlib.sha256(
        f"same-plan:{idempotency_key}".encode()
    ).hexdigest()
    with psycopg.connect(database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role service_role")
        connection.execute(
            "select set_config('request.jwt.claim.role', 'service_role', true)"
        )
        result = connection.execute(
            """
            select public.persist_project_plan(
              %s::uuid, %s::uuid, %s, %s, %s, 'project_plan_v1',
              %s, %s::jsonb, %s, %s, %s::jsonb
            )
            """,
            (
                actor_id or source["owner_id"],
                source["analysis_id"],
                idempotency_key,
                request_hash,
                plan_version,
                lifecycle_status,
                validation_summary,
                blocking_findings_count,
                warning_count,
                json.dumps(bundle),
            ),
        ).fetchone()[0]
        connection.commit()
        return result


def _claim_generation(database_url, source, idempotency_key, request_hash, *, actor_id=None):
    with psycopg.connect(database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role service_role")
        connection.execute(
            "select set_config('request.jwt.claim.role', 'service_role', true)"
        )
        result = connection.execute(
            """
            select public.claim_project_plan_generation(
              %s::uuid, %s::uuid, %s::uuid, %s, %s,
              'project-planning-test-v1', 'project_plan_v1'
            )
            """,
            (
                actor_id or source["owner_id"],
                source["analysis_id"],
                source["extraction_id"],
                idempotency_key,
                request_hash,
            ),
        ).fetchone()[0]
        connection.commit()
        return result


def _claim_blueprint(
    database_url,
    source,
    plan_id,
    idempotency_key,
    request_hash,
    *,
    actor_id=None,
):
    with psycopg.connect(database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role service_role")
        connection.execute(
            "select set_config('request.jwt.claim.role', 'service_role', true)"
        )
        result = connection.execute(
            """
            select public.claim_project_blueprint_generation(
              %s::uuid, %s::uuid, %s::uuid, %s, %s,
              'project-blueprint-test-v1', 'project_blueprint_v1', %s
            )
            """,
            (
                actor_id or source["owner_id"],
                source["project_id"],
                plan_id,
                idempotency_key,
                request_hash,
                hashlib.sha256(f"plan:{plan_id}".encode()).hexdigest(),
            ),
        ).fetchone()[0]
        connection.commit()
        return result


def _persist_blueprint(
    database_url,
    source,
    blueprint_id,
    plan_id,
    *,
    status="valid",
    content=None,
):
    content = content or {
        "schema_version": "project_blueprint_v1",
        "project": {"id": str(source["project_id"]), "name": "Phase 5A DB test"},
        "source": {
            "submission_id": str(source["submission_id"]),
            "submission_version_id": str(source["version_id"]),
            "analysis_run_id": str(source["analysis_id"]),
            "evidence_manifest_id": str(source["manifest_id"]),
            "evidence_hash": source["evidence_hash"],
            "submission_content_hash": source["content_hash"],
            "plan_id": str(plan_id),
        },
    }
    content_hash = hashlib.sha256(
        json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    with psycopg.connect(database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role service_role")
        connection.execute(
            "select set_config('request.jwt.claim.role', 'service_role', true)"
        )
        response = connection.execute(
            """
            select public.persist_project_blueprint(
              %s::uuid, %s::jsonb, %s, %s, '[]'::jsonb, 'gemini', 'test-model'
            )
            """,
            (
                blueprint_id,
                json.dumps(content),
                content_hash,
                status,
            ),
        ).fetchone()[0]
        connection.commit()
        return response


def _finish_generation(database_url, run_id, *, status, plan_id=None, error_code=None):
    with psycopg.connect(database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role service_role")
        connection.execute(
            "select set_config('request.jwt.claim.role', 'service_role', true)"
        )
        connection.execute(
            """
            select public.finish_project_plan_generation(
              %s::uuid, %s, %s::uuid, %s
            )
            """,
            (run_id, status, plan_id, error_code),
        )
        connection.commit()


def _count_plan_rows(connection, project_id):
    return {
        table: connection.execute(
            f"select count(*) from public.{table} where project_id = %s",
            (project_id,),
        ).fetchone()[0]
        for table in PLAN_TABLES
    }


def _create_newer_analysis(database_url, source):
    evidence_hash = hashlib.sha256(uuid4().bytes).hexdigest()
    with psycopg.connect(database_url) as connection:
        return _insert_analysis(connection, source, evidence_hash)


def _freshness(database_url, source, plan_id):
    with psycopg.connect(database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(source["owner_id"]),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        result = connection.execute(
            "select public.project_plan_freshness(%s::uuid)",
            (str(plan_id),),
        ).fetchone()[0]
        connection.commit()
        return result


def test_persistence_rolls_back_every_table_when_a_late_child_insert_fails(
    local_database_url, source
):
    bundle = _bundle()
    bundle["deliverable_tasks"][0]["task_id"] = str(uuid4())

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _persist(local_database_url, source, "rollback-key", bundle)

    with psycopg.connect(local_database_url) as connection:
        assert _count_plan_rows(connection, source["project_id"]) == {
            table: 0 for table in PLAN_TABLES
        }


def test_client_b_cannot_persist_a_plan_for_client_a(local_database_url, source):
    client_b_id = uuid4()
    source["extra_user_ids"].append(client_b_id)
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, client_b_id)

    with pytest.raises(psycopg.errors.InsufficientPrivilege) as error:
        _persist(
            local_database_url,
            source,
            "wrong-owner-key",
            _bundle(),
            actor_id=client_b_id,
        )
    assert error.value.sqlstate == "42501"


def test_parallel_idempotent_requests_create_one_plan_and_one_child_set(
    local_database_url, source
):
    request_count = 6
    barrier = Barrier(request_count)
    bundle = _bundle()

    def persist_concurrently(_):
        barrier.wait()
        return _persist(
            local_database_url, source, "parallel-key", bundle
        )

    with ThreadPoolExecutor(max_workers=request_count) as executor:
        results = list(executor.map(persist_concurrently, range(request_count)))

    plan_ids = {str(result["plan_id"]) for result in results}
    assert len(plan_ids) == 1
    assert sum(result["created"] is True for result in results) == 1
    assert sum(result["created"] is False for result in results) == request_count - 1
    with psycopg.connect(local_database_url) as connection:
        counts = _count_plan_rows(connection, source["project_id"])
    assert counts == {
        "project_plans": 1,
        "project_plan_modules": 1,
        "project_plan_tasks": 1,
        "project_plan_dependencies": 0,
        "project_plan_deliverables": 1,
        "project_plan_deliverable_tasks": 1,
        "project_plan_acceptance_criteria": 1,
        "project_plan_requirements": 1,
        "project_plan_requirement_coverage": 1,
        "project_plan_validation_findings": 0,
    }


def test_different_idempotency_keys_create_distinct_plans(local_database_url, source):
    first = _persist(local_database_url, source, "first-key", _bundle())
    second = _persist(local_database_url, source, "second-key", _bundle())
    assert first["created"] is True
    assert second["created"] is True
    assert first["plan_id"] != second["plan_id"]
    with psycopg.connect(local_database_url) as connection:
        assert _count_plan_rows(connection, source["project_id"])["project_plans"] == 2


def test_newer_completed_analysis_marks_existing_plan_stale(local_database_url, source):
    persisted = _persist(
        local_database_url, source, "stale-transition-key", _bundle()
    )
    _create_newer_analysis(local_database_url, source)
    with psycopg.connect(local_database_url) as connection:
        plan = connection.execute(
            "select lifecycle_status from public.project_plans where id = %s",
            (persisted["plan_id"],),
        ).fetchone()
    assert plan[0] == "stale"
    freshness = _freshness(local_database_url, source, persisted["plan_id"])
    assert freshness == {
        "plan_id": str(persisted["plan_id"]),
        "eligible": False,
        "reason": "status_not_validated",
    }


def test_current_validated_plan_passes_consumption_freshness(local_database_url, source):
    persisted = _persist(
        local_database_url, source, "current-freshness-key", _bundle()
    )
    freshness = _freshness(local_database_url, source, persisted["plan_id"])
    assert freshness == {
        "plan_id": str(persisted["plan_id"]),
        "eligible": True,
        "reason": "current",
    }


def test_delayed_persistence_from_superseded_analysis_is_created_stale(
    local_database_url, source
):
    _create_newer_analysis(local_database_url, source)
    persisted = _persist(
        local_database_url, source, "reverse-race-key", _bundle()
    )
    with psycopg.connect(local_database_url) as connection:
        plan = connection.execute(
            "select lifecycle_status from public.project_plans where id = %s",
            (persisted["plan_id"],),
        ).fetchone()
    assert persisted["created"] is True
    assert plan[0] == "stale"
    assert not _freshness(
        local_database_url, source, persisted["plan_id"]
    )["eligible"]


def test_stale_is_terminal_and_clients_cannot_update_plan_status(
    local_database_url, source
):
    persisted = _persist(
        local_database_url, source, "terminal-stale-key", _bundle()
    )
    _create_newer_analysis(local_database_url, source)

    with psycopg.connect(local_database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role postgres")
        with pytest.raises(psycopg.Error) as stale_error:
            connection.execute(
                """
                update public.project_plans
                   set lifecycle_status = 'validated'
                 where id = %s
                """,
                (persisted["plan_id"],),
            )
        assert stale_error.value.sqlstate == "55000"
        connection.rollback()

    with psycopg.connect(local_database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(source["owner_id"]),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege) as update_error:
            connection.execute(
                """
                update public.project_plans
                   set lifecycle_status = 'validated'
                 where id = %s
                """,
                (persisted["plan_id"],),
            )
        assert update_error.value.sqlstate == "42501"
        connection.rollback()


def test_generation_claim_captures_exact_analysis_manifest_and_submission(local_database_url, source):
    identity_hash = hashlib.sha256(b"phase5b-source-identity").hexdigest()
    claim = _claim_generation(local_database_url, source, "generation-source-key", identity_hash)

    assert claim["status"] == "processing"
    assert claim["claimed"] is True
    with psycopg.connect(local_database_url) as connection:
        row = connection.execute(
            """
            select source_analysis_run_id, extraction_run_id, evidence_manifest_id,
                   source_evidence_hash, source_submission_hash, source_submission_version
              from public.project_plan_generation_runs
             where id = %s
            """,
            (claim["run_id"],),
        ).fetchone()
    assert row == (
        source["analysis_id"],
        source["extraction_id"],
        source["manifest_id"],
        source["evidence_hash"],
        source["content_hash"],
        1,
    )


def test_generation_run_history_is_owner_scoped_by_rls(local_database_url, source):
    identity_hash = hashlib.sha256(b"phase5b-rls-identity").hexdigest()
    claim = _claim_generation(local_database_url, source, "owner-history-key", identity_hash)
    client_b_id = uuid4()
    source["extra_user_ids"].append(client_b_id)
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, client_b_id)
        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(source["owner_id"]),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        owner_count = connection.execute(
            "select count(*) from public.project_plan_generation_runs where project_id = %s",
            (source["project_id"],),
        ).fetchone()[0]
        connection.commit()

        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(client_b_id),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        other_client_count = connection.execute(
            "select count(*) from public.project_plan_generation_runs where project_id = %s",
            (source["project_id"],),
        ).fetchone()[0]
        connection.commit()

    assert claim["status"] == "processing"
    assert owner_count == 1
    assert other_client_count == 0


def test_concurrent_generation_claims_share_one_persisted_run(local_database_url, source):
    request_count = 6
    barrier = Barrier(request_count)
    identity_hash = hashlib.sha256(b"phase5b-parallel-identity").hexdigest()

    def claim_concurrently(_):
        barrier.wait()
        return _claim_generation(
            local_database_url,
            source,
            "parallel-generation-key",
            identity_hash,
        )

    with ThreadPoolExecutor(max_workers=request_count) as executor:
        results = list(executor.map(claim_concurrently, range(request_count)))

    assert len({str(result["run_id"]) for result in results}) == 1
    assert sum(result["claimed"] is True for result in results) == 1
    with psycopg.connect(local_database_url) as connection:
        count = connection.execute(
            "select count(*) from public.project_plan_generation_runs where project_id = %s",
            (source["project_id"],),
        ).fetchone()[0]
    assert count == 1


def test_failed_generation_can_be_reclaimed_with_the_same_idempotency_identity(
    local_database_url, source
):
    identity_hash = hashlib.sha256(b"phase5b-retry-identity").hexdigest()
    first = _claim_generation(local_database_url, source, "retry-generation-key", identity_hash)
    _finish_generation(
        local_database_url,
        first["run_id"],
        status="failed",
        error_code="provider_unavailable",
    )
    retry = _claim_generation(local_database_url, source, "retry-generation-key", identity_hash)

    assert retry["run_id"] == first["run_id"]
    assert retry["status"] == "processing"
    assert retry["claimed"] is True


def test_generation_claim_rejects_superseded_analysis_and_cross_client_access(
    local_database_url, source
):
    identity_hash = hashlib.sha256(b"phase5b-rejection-identity").hexdigest()
    _create_newer_analysis(local_database_url, source)
    with pytest.raises(psycopg.Error) as stale_error:
        _claim_generation(
            local_database_url,
            source,
            "stale-generation-key",
            identity_hash,
        )
    assert stale_error.value.sqlstate == "55000"

    client_b_id = uuid4()
    source["extra_user_ids"].append(client_b_id)
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, client_b_id)
    with pytest.raises(psycopg.errors.InsufficientPrivilege) as owner_error:
        _claim_generation(
            local_database_url,
            source,
            "cross-client-generation-key",
            identity_hash,
            actor_id=client_b_id,
        )
    assert owner_error.value.sqlstate == "42501"


def test_completed_generation_retry_returns_existing_plan_without_duplicate_children(
    local_database_url, source
):
    identity_hash = hashlib.sha256(b"phase5b-complete-identity").hexdigest()
    key = "completed-generation-key"
    claim = _claim_generation(local_database_url, source, key, identity_hash)
    persisted = _persist(
        local_database_url,
        source,
        key,
        _bundle(),
        request_hash=identity_hash,
    )
    _finish_generation(
        local_database_url,
        claim["run_id"],
        status="completed",
        plan_id=persisted["plan_id"],
    )
    retry = _claim_generation(local_database_url, source, key, identity_hash)

    assert retry["status"] == "completed"
    assert retry["plan_id"] == persisted["plan_id"]
    assert retry["claimed"] is False
    with psycopg.connect(local_database_url) as connection:
        assert _count_plan_rows(connection, source["project_id"])["project_plans"] == 1
        assert _count_plan_rows(connection, source["project_id"])["project_plan_tasks"] == 1


def test_invalid_plan_and_validation_findings_persist_together(local_database_url, source):
    bundle = _bundle()
    bundle["findings"] = [{
        "id": str(uuid4()),
        "project_id": "unused-by-rpc",
        "category": "missing_task_output",
        "severity": "critical",
        "description": "A task has no expected output.",
        "related_requirement_ids": ["REQ-A"],
        "related_module_ids": [bundle["modules"][0]["id"]],
        "related_task_ids": [bundle["tasks"][0]["id"]],
        "blocks_phase6": True,
    }]
    persisted = _persist(
        local_database_url,
        source,
        "invalid-plan-key",
        bundle,
        lifecycle_status="invalid",
        validation_summary='{"valid":false}',
        blocking_findings_count=1,
    )

    with psycopg.connect(local_database_url) as connection:
        plan_status, finding_count = connection.execute(
            """
            select p.lifecycle_status,
                   (select count(*) from public.project_plan_validation_findings f
                     where f.plan_id = p.id)
              from public.project_plans p where p.id = %s
            """,
            (persisted["plan_id"],),
        ).fetchone()
    assert plan_status == "invalid"
    assert finding_count == 1


def test_persistence_function_has_restricted_privileges_and_pinned_search_path(
    local_database_url,
):
    signature = (
        "public.persist_project_plan(uuid,uuid,text,text,integer,text,text,"
        "jsonb,integer,integer,jsonb)"
    )
    with psycopg.connect(local_database_url) as connection:
        can_client_execute = connection.execute(
            "select has_function_privilege('authenticated', %s, 'execute')",
            (signature,),
        ).fetchone()[0]
        can_service_execute = connection.execute(
            "select has_function_privilege('service_role', %s, 'execute')",
            (signature,),
        ).fetchone()[0]
        freshness_client_execute = connection.execute(
            """
            select has_function_privilege(
              'authenticated', 'public.project_plan_freshness(uuid)', 'execute'
            )
            """
        ).fetchone()[0]
        freshness_config = connection.execute(
            """
            select proconfig
              from pg_catalog.pg_proc
             where oid = 'public.project_plan_freshness(uuid)'::regprocedure
            """
        ).fetchone()[0]
        stale_trigger_config = connection.execute(
            """
            select proconfig
              from pg_catalog.pg_proc
             where oid = 'public.mark_project_plans_stale_after_analysis_completion()'::regprocedure
            """
        ).fetchone()[0]
        plan_client_update = connection.execute(
            "select has_table_privilege('authenticated', 'public.project_plans', 'update')"
        ).fetchone()[0]
        service_plan_update = connection.execute(
            "select has_table_privilege('service_role', 'public.project_plans', 'update')"
        ).fetchone()[0]
        generation_select = connection.execute(
            "select has_table_privilege('authenticated', 'public.project_plan_generation_runs', 'select')"
        ).fetchone()[0]
        generation_client_update = connection.execute(
            "select has_table_privilege('authenticated', 'public.project_plan_generation_runs', 'update')"
        ).fetchone()[0]
        generation_service_update = connection.execute(
            "select has_table_privilege('service_role', 'public.project_plan_generation_runs', 'update')"
        ).fetchone()[0]
        claim_service_execute = connection.execute(
            """
            select has_function_privilege(
              'service_role',
              'public.claim_project_plan_generation(uuid,uuid,uuid,text,text,text,text)',
              'execute'
            )
            """
        ).fetchone()[0]
        claim_client_execute = connection.execute(
            """
            select has_function_privilege(
              'authenticated',
              'public.claim_project_plan_generation(uuid,uuid,uuid,text,text,text,text)',
              'execute'
            )
            """
        ).fetchone()[0]
        config = connection.execute(
            """
            select proconfig
              from pg_catalog.pg_proc
             where oid = %s::regprocedure
            """,
            (signature,),
        ).fetchone()[0]
    assert can_client_execute is False
    assert can_service_execute is True
    assert freshness_client_execute is True
    assert plan_client_update is False
    assert service_plan_update is False
    assert generation_select is True
    assert generation_client_update is False
    assert generation_service_update is False
    assert claim_service_execute is True
    assert claim_client_execute is False
    assert "search_path=pg_catalog, public" in config
    assert "search_path=pg_catalog, public" in freshness_config
    assert "search_path=pg_catalog, public" in stale_trigger_config


def test_blueprint_persistence_is_atomic_versioned_and_idempotent(local_database_url, source):
    plan = _persist(local_database_url, source, "phase6-plan", _bundle())
    request_hash = hashlib.sha256(b"phase6-idempotency").hexdigest()
    claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "blueprint-key",
        request_hash,
    )
    assert claim["claimed"] is True
    persisted = _persist_blueprint(
        local_database_url, source, claim["blueprint_id"], plan["plan_id"]
    )
    assert persisted["blueprint_id"] == claim["blueprint_id"]

    retry = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "blueprint-key",
        request_hash,
    )
    assert retry["blueprint_id"] == claim["blueprint_id"]
    assert retry["blueprint_version"] == 1
    assert retry["generation_status"] == "generated"
    assert retry["claimed"] is False

    next_claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "blueprint-key-v2",
        hashlib.sha256(b"phase6-idempotency-v2").hexdigest(),
    )
    assert next_claim["blueprint_version"] == 2
    with psycopg.connect(local_database_url) as connection:
        rows = connection.execute(
            """
            select blueprint_version, lifecycle_status, generation_status,
                   validation_status, source_plan_id, content_hash
              from public.project_blueprint_versions
             where project_id = %s
             order by blueprint_version
            """,
            (source["project_id"],),
        ).fetchall()
    assert [
        (*row[:4], str(row[4])) for row in rows
    ] == [
        (1, "valid", "generated", "valid", str(plan["plan_id"])),
        (2, "pending", "pending", "pending", str(plan["plan_id"])),
    ]
    assert rows[0][5] is not None


def test_blueprint_concurrent_claims_share_one_version(local_database_url, source):
    plan = _persist(local_database_url, source, "phase6-concurrent-plan", _bundle())
    request_hash = hashlib.sha256(b"phase6-parallel-claim").hexdigest()
    request_count = 6
    barrier = Barrier(request_count)

    def claim_concurrently(_):
        barrier.wait()
        return _claim_blueprint(
            local_database_url,
            source,
            plan["plan_id"],
            "parallel-blueprint-key",
            request_hash,
        )

    with ThreadPoolExecutor(max_workers=request_count) as executor:
        claims = list(executor.map(claim_concurrently, range(request_count)))
    assert len({claim["blueprint_id"] for claim in claims}) == 1
    assert len({claim["blueprint_version"] for claim in claims}) == 1
    assert sum(claim["claimed"] is True for claim in claims) == 1
    with psycopg.connect(local_database_url) as connection:
        count = connection.execute(
            "select count(*) from public.project_blueprint_versions where project_id = %s",
            (source["project_id"],),
        ).fetchone()[0]
    assert count == 1


def test_blueprint_rls_and_cross_client_ownership(local_database_url, source):
    plan = _persist(local_database_url, source, "phase6-owner-plan", _bundle())
    claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "owner-blueprint",
        hashlib.sha256(b"owner-blueprint").hexdigest(),
    )
    _persist_blueprint(local_database_url, source, claim["blueprint_id"], plan["plan_id"])
    client_b_id = uuid4()
    source["extra_user_ids"].append(client_b_id)
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, client_b_id)
        for actor_id, expected in ((source["owner_id"], 1), (client_b_id, 0)):
            connection.execute("begin")
            connection.execute("set local role authenticated")
            connection.execute(
                "select set_config('request.jwt.claim.sub', %s, true)",
                (str(actor_id),),
            )
            connection.execute(
                "select set_config('request.jwt.claim.role', 'authenticated', true)"
            )
            visible = connection.execute(
                "select count(*) from public.project_blueprint_versions where project_id = %s",
                (source["project_id"],),
            ).fetchone()[0]
            connection.commit()
            assert visible == expected

    with pytest.raises(psycopg.errors.InsufficientPrivilege) as error:
        _claim_blueprint(
            local_database_url,
            source,
            plan["plan_id"],
            "client-b-blueprint",
            hashlib.sha256(b"client-b-blueprint").hexdigest(),
            actor_id=client_b_id,
        )
    assert error.value.sqlstate == "42501"


def test_stale_plan_propagates_to_blueprints_and_generated_content_is_immutable(
    local_database_url, source
):
    plan = _persist(local_database_url, source, "phase6-stale-plan", _bundle())
    claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "stale-blueprint",
        hashlib.sha256(b"stale-blueprint").hexdigest(),
    )
    _persist_blueprint(local_database_url, source, claim["blueprint_id"], plan["plan_id"])
    _create_newer_analysis(local_database_url, source)

    with psycopg.connect(local_database_url) as connection:
        status_value = connection.execute(
            "select lifecycle_status from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]
    assert status_value == "stale"

    with psycopg.connect(local_database_url) as connection:
        with pytest.raises(psycopg.Error) as error:
            connection.execute(
                """
                update public.project_blueprint_versions
                   set lifecycle_status = 'valid'
                 where id = %s
                """,
                (claim["blueprint_id"],),
            )
        assert error.value.sqlstate == "55000"
        connection.rollback()


def test_failed_blueprint_persistence_rolls_back_without_publishing_partial_content(
    local_database_url, source
):
    plan = _persist(local_database_url, source, "phase6-rollback-plan", _bundle())
    claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "rollback-blueprint",
        hashlib.sha256(b"rollback-blueprint").hexdigest(),
    )
    with psycopg.connect(local_database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role service_role")
        connection.execute(
            "select set_config('request.jwt.claim.role', 'service_role', true)"
        )
        with pytest.raises(psycopg.Error) as error:
            connection.execute(
                """
                select public.persist_project_blueprint(
                  %s::uuid, '{}'::jsonb, %s, 'invalid', '[]'::jsonb,
                  'gemini', 'test-model'
                )
                """,
                (claim["blueprint_id"], "f" * 64),
            )
        assert error.value.sqlstate == "22023"
        connection.rollback()
        generation_status, validation_status, content_hash = connection.execute(
            """
            select generation_status, validation_status, content_hash
              from public.project_blueprint_versions where id = %s
            """,
            (claim["blueprint_id"],),
        ).fetchone()
    assert (generation_status, validation_status, content_hash) == ("pending", "pending", None)


def test_blueprint_generation_failure_is_retryable_with_same_identity(local_database_url, source):
    plan = _persist(local_database_url, source, "phase6-retry-plan", _bundle())
    request_hash = hashlib.sha256(b"phase6-retry").hexdigest()
    claim = _claim_blueprint(
        local_database_url, source, plan["plan_id"], "retry-blueprint", request_hash
    )
    with psycopg.connect(local_database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role service_role")
        connection.execute(
            "select set_config('request.jwt.claim.role', 'service_role', true)"
        )
        connection.execute(
            "select public.finish_project_blueprint_generation(%s::uuid, 'provider_timeout')",
            (claim["blueprint_id"],),
        )
        connection.commit()
    retry = _claim_blueprint(
        local_database_url, source, plan["plan_id"], "retry-blueprint", request_hash
    )
    assert retry["blueprint_id"] == claim["blueprint_id"]
    assert retry["claimed"] is True
    assert retry["generation_status"] == "pending"


def _phase7_blueprint(database_url, source, suffix):
    plan = _persist(database_url, source, f"{suffix}-plan", _bundle())
    claim = _claim_blueprint(
        database_url,
        source,
        plan["plan_id"],
        f"{suffix}-blueprint",
        hashlib.sha256(f"{suffix}-blueprint".encode()).hexdigest(),
    )
    _persist_blueprint(database_url, source, claim["blueprint_id"], plan["plan_id"])
    return plan, claim


def _as_authenticated_user(database_url, actor_id, statement, params):
    with psycopg.connect(database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role authenticated")
        connection.execute(
            "select set_config('request.jwt.claim.sub', %s, true)",
            (str(actor_id),),
        )
        connection.execute(
            "select set_config('request.jwt.claim.role', 'authenticated', true)"
        )
        result = connection.execute(statement, params).fetchone()[0]
        connection.commit()
        return result


def _request_revision(database_url, source, blueprint_id, *, proposed=False, key="phase7-revision-idempotency"):
    return _as_authenticated_user(
        database_url,
        source["owner_id"],
        """
        select public.request_project_blueprint_revision(
          %s::uuid, %s::uuid, %s::jsonb, %s, %s, %s
        )
        """,
        (
            source["project_id"],
            blueprint_id,
            json.dumps({
                "sections": ["tasks"],
                "task_ids": [],
                "details": "Clarify the expected output for the selected task.",
            }),
            "Keep client requirements unchanged.",
            proposed,
            key,
        ),
    )


def _approve(database_url, source, blueprint_id, content_hash):
    return _as_authenticated_user(
        database_url,
        source["owner_id"],
        "select public.approve_project_blueprint(%s::uuid, %s::uuid, %s)",
        (source["project_id"], blueprint_id, content_hash),
    )


def _publish(database_url, source, blueprint_id, approval_id, content_hash):
    return _as_authenticated_user(
        database_url,
        source["owner_id"],
        """
        select public.publish_approved_project_blueprint(
          %s::uuid, %s::uuid, %s::uuid, %s
        )
        """,
        (source["project_id"], blueprint_id, approval_id, content_hash),
    )


def test_phase7_revision_request_is_exact_version_idempotent_and_append_only(
    local_database_url, source
):
    _plan, claim = _phase7_blueprint(local_database_url, source, "phase7-revision")
    with psycopg.connect(local_database_url) as connection:
        original = connection.execute(
            "select content, content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()

    created = _request_revision(local_database_url, source, claim["blueprint_id"])
    retry = _request_revision(local_database_url, source, claim["blueprint_id"])
    assert created["revision_request_id"] == retry["revision_request_id"]
    with psycopg.connect(local_database_url) as connection:
        unchanged = connection.execute(
            "select content, content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()
        count = connection.execute(
            "select count(*) from public.blueprint_revision_requests where blueprint_id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]
    assert unchanged == original
    assert count == 1
    with pytest.raises(psycopg.Error) as approval_error:
        _approve(local_database_url, source, claim["blueprint_id"], original[1])
    assert approval_error.value.sqlstate == "55000"

    with psycopg.connect(local_database_url) as connection:
        with pytest.raises(psycopg.Error) as update_error:
            connection.execute(
                "update public.blueprint_revision_requests set comments = 'changed' where id = %s",
                (created["revision_request_id"],),
            )
        assert update_error.value.sqlstate == "55000"
        connection.rollback()


def test_phase7_revision_request_and_transitions_are_owner_scoped(local_database_url, source):
    _plan, claim = _phase7_blueprint(local_database_url, source, "phase7-owner")
    other_client = uuid4()
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, other_client)

    with pytest.raises(psycopg.Error) as request_error:
        _as_authenticated_user(
            local_database_url,
            other_client,
            """
            select public.request_project_blueprint_revision(
              %s::uuid, %s::uuid, %s::jsonb, null, false, 'cross-client'
            )
            """,
            (
                source["project_id"],
                claim["blueprint_id"],
                json.dumps({
                    "sections": ["tasks"],
                    "task_ids": [],
                    "details": "Cross-client request.",
                }),
            ),
        )
    assert request_error.value.sqlstate == "P0002"

    with pytest.raises(psycopg.Error) as approval_error:
        _as_authenticated_user(
            local_database_url,
            other_client,
            "select public.approve_project_blueprint(%s::uuid, %s::uuid, %s)",
            (source["project_id"], claim["blueprint_id"], "a" * 64),
        )
    assert approval_error.value.sqlstate == "P0002"


def test_phase7_proposed_requirement_change_cannot_generate_revision(
    local_database_url, source
):
    _plan, claim = _phase7_blueprint(local_database_url, source, "phase7-proposed")
    request = _as_authenticated_user(
        local_database_url,
        source["owner_id"],
        """
        select public.request_project_blueprint_revision(
          %s::uuid, %s::uuid, %s::jsonb, null, true, 'proposed-change'
        )
        """,
        (
            source["project_id"],
            claim["blueprint_id"],
            json.dumps({
                "sections": ["requirements"],
                "task_ids": [],
                "details": "Propose adding a new requirement.",
            }),
        ),
    )
    with pytest.raises(psycopg.Error) as generation_error:
        _as_authenticated_user(
            local_database_url,
            source["owner_id"],
            """
            select public.record_project_blueprint_revision_generation(
              %s::uuid, %s::uuid, %s::uuid
            )
            """,
            (source["project_id"], request["revision_request_id"], uuid4()),
        )
    assert generation_error.value.sqlstate == "55000"


def test_phase7_stale_blueprint_cannot_be_approved(local_database_url, source):
    _plan, claim = _phase7_blueprint(local_database_url, source, "phase7-stale-approval")
    with psycopg.connect(local_database_url) as connection:
        content_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]
    _create_newer_analysis(local_database_url, source)
    with pytest.raises(psycopg.Error) as stale_error:
        _approve(local_database_url, source, claim["blueprint_id"], content_hash)
    assert stale_error.value.sqlstate == "55000"


def test_phase7_superseded_blueprint_cannot_be_approved(local_database_url, source):
    plan, old = _phase7_blueprint(local_database_url, source, "phase7-superseded-old")
    newer_claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "phase7-superseded-new",
        hashlib.sha256(b"phase7-superseded-new").hexdigest(),
    )
    _persist_blueprint(
        local_database_url, source, newer_claim["blueprint_id"], plan["plan_id"]
    )
    with psycopg.connect(local_database_url) as connection:
        old_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (old["blueprint_id"],),
        ).fetchone()[0]
        new_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (newer_claim["blueprint_id"],),
        ).fetchone()[0]
    with pytest.raises(psycopg.Error) as superseded_error:
        _approve(local_database_url, source, old["blueprint_id"], old_hash)
    assert superseded_error.value.sqlstate == "55000"
    assert _approve(
        local_database_url, source, newer_claim["blueprint_id"], new_hash
    )["blueprint_id"] == newer_claim["blueprint_id"]


def test_phase7_revised_generation_links_new_plan_without_mutating_previous_version(
    local_database_url, source
):
    _original_plan, original_claim = _phase7_blueprint(
        local_database_url, source, "phase7-revision-generation"
    )
    revision = _request_revision(
        local_database_url, source, original_claim["blueprint_id"]
    )
    new_plan = _persist(
        local_database_url,
        source,
        "phase7-revision-new-plan",
        _bundle(),
        plan_version=2,
    )
    revised_claim = _claim_blueprint(
        local_database_url,
        source,
        new_plan["plan_id"],
        "phase7-revision-new-blueprint",
        hashlib.sha256(b"phase7-revision-new-blueprint").hexdigest(),
    )
    _persist_blueprint(
        local_database_url, source, revised_claim["blueprint_id"], new_plan["plan_id"]
    )

    recorded = _as_authenticated_user(
        local_database_url,
        source["owner_id"],
        """
        select public.record_project_blueprint_revision_generation(
          %s::uuid, %s::uuid, %s::uuid
        )
        """,
        (
            source["project_id"],
            revision["revision_request_id"],
            revised_claim["blueprint_id"],
        ),
    )
    assert recorded["generated_blueprint_id"] == revised_claim["blueprint_id"]

    with psycopg.connect(local_database_url) as connection:
        original = connection.execute(
            "select content, content_hash from public.project_blueprint_versions where id = %s",
            (original_claim["blueprint_id"],),
        ).fetchone()
        assert connection.execute(
            "select count(*) from public.blueprint_revision_generations where revision_request_id = %s",
            (revision["revision_request_id"],),
        ).fetchone()[0] == 1
        assert connection.execute(
            "select source_plan_id from public.project_blueprint_versions where id = %s",
            (revised_claim["blueprint_id"],),
        ).fetchone()[0] == UUID(str(new_plan["plan_id"]))
    assert original[0] is not None and original[1] is not None


def test_phase7_approval_and_publication_require_exact_hash_and_are_idempotent(
    local_database_url, source
):
    _plan, claim = _phase7_blueprint(local_database_url, source, "phase7-publication")
    with psycopg.connect(local_database_url) as connection:
        content_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]

    with pytest.raises(psycopg.Error) as wrong_hash:
        _approve(local_database_url, source, claim["blueprint_id"], "f" * 64)
    assert wrong_hash.value.sqlstate == "55000"
    approval = _approve(local_database_url, source, claim["blueprint_id"], content_hash)
    assert _approve(
        local_database_url, source, claim["blueprint_id"], content_hash
    )["approval_id"] == approval["approval_id"]

    with pytest.raises(psycopg.Error) as wrong_approval:
        _publish(
            local_database_url, source, claim["blueprint_id"], uuid4(), content_hash
        )
    assert wrong_approval.value.sqlstate == "55000"
    publication = _publish(
        local_database_url,
        source,
        claim["blueprint_id"],
        approval["approval_id"],
        content_hash,
    )
    assert _publish(
        local_database_url,
        source,
        claim["blueprint_id"],
        approval["approval_id"],
        content_hash,
    )["publication_id"] == publication["publication_id"]


@pytest.mark.parametrize("operation", ["approval", "publication"])
def test_phase7_transition_rolls_back_if_audit_event_insert_fails(
    local_database_url, source, operation
):
    _plan, claim = _phase7_blueprint(
        local_database_url, source, f"phase7-rollback-{operation}"
    )
    if operation == "publication":
        with psycopg.connect(local_database_url) as connection:
            content_hash = connection.execute(
                "select content_hash from public.project_blueprint_versions where id = %s",
                (claim["blueprint_id"],),
            ).fetchone()[0]
        approval = _approve(
            local_database_url, source, claim["blueprint_id"], content_hash
        )
    else:
        approval = None
    with psycopg.connect(local_database_url) as connection:
        content_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]
        connection.execute(
            """
            create or replace function public.phase7_reject_test_event()
            returns trigger language plpgsql as $$
            begin
              raise exception 'test audit failure';
            end
            $$
            """
        )
        connection.execute(
            """
            create trigger phase7_reject_test_event
            before insert on public.blueprint_lifecycle_events
            for each row execute function public.phase7_reject_test_event()
            """
        )

    try:
        if operation == "approval":
            with pytest.raises(psycopg.Error):
                _approve(local_database_url, source, claim["blueprint_id"], content_hash)
            table = "blueprint_approvals"
        else:
            with pytest.raises(psycopg.Error):
                _publish(
                    local_database_url, source, claim["blueprint_id"],
                    approval["approval_id"], content_hash,
                )
            table = "blueprint_publications"
        with psycopg.connect(local_database_url) as connection:
            count = connection.execute(
                f"select count(*) from public.{table} where blueprint_id = %s",
                (claim["blueprint_id"],),
            ).fetchone()[0]
        assert count == 0
    finally:
        with psycopg.connect(local_database_url) as connection:
            connection.execute(
                "drop trigger if exists phase7_reject_test_event on public.blueprint_lifecycle_events"
            )
            connection.execute("drop function if exists public.phase7_reject_test_event()")


def test_phase8_materialized_publication_is_the_learner_runtime_source(
    local_database_url, source, monkeypatch
):
    bundle = _bundle()
    plan = _persist(local_database_url, source, "phase8-runtime-plan", bundle)
    claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "phase8-runtime-blueprint",
        hashlib.sha256(b"phase8-runtime-blueprint").hexdigest(),
    )
    module = bundle["modules"][0]
    source_task = bundle["tasks"][0]
    source_deliverable = bundle["deliverables"][0]
    source_criterion = bundle["acceptance_criteria"][0]
    runtime_content = {
        "schema_version": "project_blueprint_v1",
        "project": {"id": str(source["project_id"]), "name": "Phase 8 DB test"},
        "source": {
            "submission_id": str(source["submission_id"]),
            "submission_version_id": str(source["version_id"]),
            "analysis_run_id": str(source["analysis_id"]),
            "evidence_manifest_id": str(source["manifest_id"]),
            "evidence_hash": source["evidence_hash"],
            "submission_content_hash": source["content_hash"],
            "plan_id": str(plan["plan_id"]),
        },
        "modules": [{
            "id": module["id"],
            "name": module["name"],
            "description": module["description"],
            "objective": module["objective"],
            "requirement_ids": module["requirement_ids"],
            "expected_outputs": module["expected_outputs"],
            "position": module["position"],
        }],
        "tasks": [{
            "id": source_task["id"],
            "module_id": source_task["module_id"],
            "title": source_task["title"],
            "description": source_task["description"],
            "objective": source_task["objective"],
            "task_type": source_task["task_type"],
            "requirement_ids": source_task["requirement_ids"],
            "required_skills": ["Demand forecasting"],
            "technologies": source_task["technologies"],
            "tools": source_task["tools"],
            "expected_output": source_task["expected_output"],
            "complexity": source_task["complexity"],
            "status": source_task["initial_status"],
            "position": source_task["position"],
        }],
        "dependencies": [],
        "deliverables": [{
            "id": source_deliverable["id"],
            "description": source_deliverable["description"],
            "format_type": source_deliverable["format_type"],
            "requirement_ids": source_deliverable["requirement_ids"],
            "task_ids": [source_task["id"]],
        }],
        "acceptance_criteria": [{
            "id": source_criterion["id"],
            "description": source_criterion["description"],
            "task_id": source_criterion["task_id"],
            "deliverable_id": source_criterion["deliverable_id"],
            "validation_metadata": source_criterion["validation_metadata"],
        }],
        "resources": {"client_provided": [], "optional_datasets": []},
    }
    _persist_blueprint(
        local_database_url,
        source,
        claim["blueprint_id"],
        plan["plan_id"],
        content=runtime_content,
    )
    with psycopg.connect(local_database_url) as connection:
        content_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]
        project_status = connection.execute(
            "select status from public.projects where id = %s",
            (source["project_id"],),
        ).fetchone()[0]
    assert project_status == "draft"
    learner_id = uuid4()
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, learner_id, "learner")
    statement = "select public.get_current_published_project_blueprint(%s::uuid)"
    materialize_statement = (
        "select public.materialize_published_project_blueprint(%s::uuid, %s::uuid)"
    )
    with pytest.raises(psycopg.Error) as unpublished:
        _as_authenticated_user(
            local_database_url, learner_id, statement, (source["project_id"],)
        )
    assert unpublished.value.sqlstate == "P0002"

    with pytest.raises(psycopg.Error) as unapproved:
        _as_authenticated_user(
            local_database_url,
            source["owner_id"],
            materialize_statement,
            (source["project_id"], claim["blueprint_id"]),
        )
    assert unapproved.value.sqlstate == "55000"

    with pytest.raises(psycopg.Error) as wrong_blueprint:
        _as_authenticated_user(
            local_database_url,
            source["owner_id"],
            materialize_statement,
            (source["project_id"], uuid4()),
        )
    assert wrong_blueprint.value.sqlstate == "55000"

    approval = _approve(
        local_database_url, source, claim["blueprint_id"], content_hash
    )
    _publish(
        local_database_url, source, claim["blueprint_id"],
        approval["approval_id"], content_hash,
    )
    unauthorized_business_id = uuid4()
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, unauthorized_business_id, "business")
    with pytest.raises(psycopg.Error) as unauthorized_business:
        _as_authenticated_user(
            local_database_url,
            unauthorized_business_id,
            materialize_statement,
            (source["project_id"], claim["blueprint_id"]),
        )
    assert unauthorized_business.value.sqlstate == "P0002"

    with pytest.raises(psycopg.Error) as not_materialized:
        _as_authenticated_user(
            local_database_url, learner_id, statement, (source["project_id"],)
        )
    assert not_materialized.value.sqlstate == "P0002"

    materialized = _as_authenticated_user(
        local_database_url,
        source["owner_id"],
        materialize_statement,
        (source["project_id"], claim["blueprint_id"]),
    )
    assert materialized["status"] == "materialized"
    assert materialized["blueprint_id"] == claim["blueprint_id"]
    assert materialized["content_hash"] == content_hash
    retried = _as_authenticated_user(
        local_database_url,
        source["owner_id"],
        materialize_statement,
        (source["project_id"], claim["blueprint_id"]),
    )
    assert retried["status"] == "already_materialized"
    assert retried["release_id"] == materialized["release_id"]

    result = _as_authenticated_user(local_database_url, learner_id, statement, (source["project_id"],))
    assert result["id"] == claim["blueprint_id"]
    assert result["content_hash"] == content_hash
    assert result["release_id"] == materialized["release_id"]

    with psycopg.connect(local_database_url) as connection:
        runtime_task_id = connection.execute(
            "select id from public.tasks where release_id = %s",
            (materialized["release_id"],),
        ).fetchone()[0]
    other_learner_id = uuid4()
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, other_learner_id, "learner")
        other_simulation_id = uuid4()
        other_submission_id = uuid4()
        connection.execute(
            """
            insert into public.simulations (
              id, learner_id, project_id, current_task_id, release_id, status
            ) values (%s, %s, %s, %s, %s, 'active')
            """,
            (
                other_simulation_id,
                other_learner_id,
                source["project_id"],
                runtime_task_id,
                materialized["release_id"],
            ),
        )
        connection.execute(
            """
            insert into public.submissions (
              id, simulation_id, task_id, learner_id, content, status, submitted_at
            ) values (%s, %s, %s, %s, '{}'::jsonb, 'submitted', clock_timestamp())
            """,
            (
                other_submission_id,
                other_simulation_id,
                runtime_task_id,
                other_learner_id,
            ),
        )
        connection.execute(
            """
            insert into public.evaluations (
              submission_id, evaluation_type, status, deterministic_result
            ) values (%s, 'deterministic', 'completed', '{"status":"passed"}'::jsonb)
            """,
            (other_submission_id,),
        )

    blueprint_content = SimpleNamespace(
        project=SimpleNamespace(name="Phase 8 DB test"),
        overview=SimpleNamespace(
            business_problem=SimpleNamespace(description="Synthetic database project"),
            objectives=[],
            expected_outcomes=[],
        ),
        scope=SimpleNamespace(
            included_requirement_ids=[],
            excluded_requirements=[],
            explicit_exclusions=[],
            exclusions_missing=False,
        ),
        functional_requirements=[],
        non_functional_requirements=[],
        modules=[
            SimpleNamespace(
                id=UUID(str(module["id"])),
                name=module["name"],
                description=module["description"],
                objective=module["objective"],
                expected_outputs=module["expected_outputs"],
            )
        ],
        tasks=[
            SimpleNamespace(
                id=UUID(str(source_task["id"])),
                title=source_task["title"],
                description=source_task["description"],
                objective=source_task["objective"],
                module_id=UUID(str(module["id"])),
                required_skills=["Demand forecasting"],
                complexity=source_task["complexity"],
                status=source_task["initial_status"],
            )
        ],
        dependencies=[],
        deliverables=[
            SimpleNamespace(
                id=UUID(str(source_deliverable["id"])),
                description=source_deliverable["description"],
            )
        ],
        acceptance_criteria=[],
    )
    monkeypatch.setattr(
        project_manager_service.ProjectBlueprintContent,
        "model_validate",
        staticmethod(lambda _content: blueprint_content),
    )
    user_client = _AuthenticatedDatabaseClient(local_database_url, learner_id)
    def learner_runtime_counts():
        with psycopg.connect(local_database_url) as connection:
            return connection.execute(
                """
                select
                  (select count(*) from public.project_blueprint_versions
                    where id = %s),
                  (select count(*) from public.project_releases
                    where id = %s),
                  (select count(*) from public.tasks
                    where release_id = %s),
                  (select count(*) from public.simulations
                    where project_id = %s and release_id = %s),
                  (select count(*) from public.submissions s
                    join public.simulations sim on sim.id = s.simulation_id
                   where sim.project_id = %s and sim.release_id = %s),
                  (select count(*) from public.evaluations e
                    join public.submissions s on s.id = e.submission_id
                    join public.simulations sim on sim.id = s.simulation_id
                   where sim.project_id = %s and sim.release_id = %s)
                """,
                (
                    claim["blueprint_id"],
                    materialized["release_id"],
                    materialized["release_id"],
                    source["project_id"],
                    materialized["release_id"],
                    source["project_id"],
                    materialized["release_id"],
                    source["project_id"],
                    materialized["release_id"],
                ),
            ).fetchone()

    before_runtime_counts = learner_runtime_counts()
    manager_context = project_manager_service.get_project_manager_context(
        user_client,
        learner_id=str(learner_id),
        project_id=source["project_id"],
    )
    assert str(manager_context.blueprint_id) == str(claim["blueprint_id"])
    assert str(manager_context.release_id) == str(materialized["release_id"])
    assert manager_context.tasks[0].task_id == runtime_task_id
    assert manager_context.tasks[0].status == "pending"
    assert manager_context.progress_summary == (
        "0 of 1 tasks are completed (0.0%). 0 in progress, "
        "0 blocked by incomplete dependencies, and 1 pending."
    )
    assert manager_context.tasks[0].deliverables == ["Forecast report"]
    assert manager_context.tasks[0].acceptance_criteria == [
        "The report contains a forecast."
    ]
    assert learner_runtime_counts() == before_runtime_counts
    with psycopg.connect(local_database_url) as connection:
        connection.execute("begin")
        connection.execute("set local role anon")
        connection.execute(
            "select set_config('request.jwt.claim.role', 'anon', true)"
        )
        with pytest.raises(psycopg.Error) as unauthenticated:
            connection.execute(statement, (source["project_id"],))
    assert unauthenticated.value.sqlstate == "42501"

    with psycopg.connect(local_database_url) as connection:
        runtime_task = connection.execute(
            """
            select id, source_blueprint_version_id, source_blueprint_task_id,
                   source_requirement_ids, release_id
              from public.tasks where release_id = %s
            """,
            (materialized["release_id"],),
        ).fetchone()
        assert runtime_task is not None
        assert str(runtime_task[1]) == str(claim["blueprint_id"])
        assert runtime_task[2] is not None
        assert runtime_task[3] == source_task["requirement_ids"]
        assert str(runtime_task[4]) == materialized["release_id"]
        runtime_module = connection.execute(
            """
            select source_blueprint_module_id, source_requirement_ids, release_id
              from public.modules where release_id = %s
            """,
            (materialized["release_id"],),
        ).fetchone()
        assert runtime_module is not None
        assert str(runtime_module[0]) == str(module["id"])
        assert runtime_module[1] == module["requirement_ids"]
        assert str(runtime_module[2]) == materialized["release_id"]
        assert connection.execute(
            "select count(*) from public.project_release_deliverables where release_id = %s",
            (materialized["release_id"],),
        ).fetchone()[0] == 1
        assert connection.execute(
            "select count(*) from public.project_release_acceptance_criteria where release_id = %s",
            (materialized["release_id"],),
        ).fetchone()[0] == 1
        assert connection.execute(
            """
            select count(*) from public.project_releases
             where source_blueprint_version_id = %s
            """,
            (claim["blueprint_id"],),
        ).fetchone()[0] == 1
        runtime_task_id = runtime_task[0]

    learner_runtime = _as_authenticated_user(
        local_database_url,
        learner_id,
        """
        select jsonb_build_object(
          'project', (
            select to_jsonb(p) from public.projects p where p.id = %s
          ),
          'modules', coalesce((
            select jsonb_agg(to_jsonb(m)) from public.modules m where m.release_id = %s
          ), '[]'::jsonb),
          'tasks', coalesce((
            select jsonb_agg(to_jsonb(t)) from public.tasks t where t.release_id = %s
          ), '[]'::jsonb)
        )
        """,
        (
            source["project_id"],
            materialized["release_id"],
            materialized["release_id"],
        ),
    )
    assert learner_runtime["project"]["published_release_id"] == materialized["release_id"]
    assert len(learner_runtime["modules"]) == 1
    assert len(learner_runtime["tasks"]) == 1
    assert learner_runtime["tasks"][0]["id"] == str(runtime_task_id)

    newer_claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "phase7-learner-unpublished-version",
        hashlib.sha256(b"phase7-learner-unpublished-version").hexdigest(),
    )
    _persist_blueprint(
        local_database_url,
        source,
        newer_claim["blueprint_id"],
        plan["plan_id"],
        content=runtime_content,
    )
    still_published = _as_authenticated_user(
        local_database_url, learner_id, statement, (source["project_id"],)
    )
    assert still_published["id"] == claim["blueprint_id"]
    with pytest.raises(psycopg.Error) as unpublished_version:
        _as_authenticated_user(
            local_database_url,
            source["owner_id"],
            materialize_statement,
            (source["project_id"], newer_claim["blueprint_id"]),
        )
    assert unpublished_version.value.sqlstate == "55000"

    with psycopg.connect(local_database_url) as connection:
        simulation_id = uuid4()
        submission_id = uuid4()
        connection.execute(
            """
            insert into public.simulations (
              id, learner_id, project_id, current_task_id, release_id, status
            ) values (%s, %s, %s, %s, %s, 'active')
            """,
            (
                simulation_id,
                learner_id,
                source["project_id"],
                runtime_task_id,
                materialized["release_id"],
            ),
        )
        connection.execute(
            """
            insert into public.submissions (
              id, simulation_id, task_id, learner_id, attempt_number,
              content, status, submitted_at
            ) values (%s, %s, %s, %s, 1, '{"response":"work"}', 'submitted', now())
            """,
            (submission_id, simulation_id, runtime_task_id, learner_id),
        )

    newer_hash = _as_authenticated_user(
        local_database_url,
        source["owner_id"],
        "select content_hash from public.project_blueprint_versions where id = %s",
        (newer_claim["blueprint_id"],),
    )
    newer_approval = _approve(
        local_database_url, source, newer_claim["blueprint_id"], newer_hash
    )
    _publish(
        local_database_url,
        source,
        newer_claim["blueprint_id"],
        newer_approval["approval_id"],
        newer_hash,
    )
    next_materialization = _as_authenticated_user(
        local_database_url,
        source["owner_id"],
        materialize_statement,
        (source["project_id"], newer_claim["blueprint_id"]),
    )
    assert next_materialization["status"] == "materialized"
    assert next_materialization["release_id"] != materialized["release_id"]

    with psycopg.connect(local_database_url) as connection:
        assert connection.execute(
            "select status from public.project_releases where id = %s",
            (materialized["release_id"],),
        ).fetchone()[0] == "superseded"
        assert connection.execute(
            "select count(*) from public.tasks where release_id = %s",
            (materialized["release_id"],),
        ).fetchone()[0] == 1
        assert connection.execute(
            """
            select count(*) from public.simulations
             where id = %s and release_id = %s and current_task_id = %s
            """,
            (simulation_id, materialized["release_id"], runtime_task_id),
        ).fetchone()[0] == 1
        assert connection.execute(
            "select count(*) from public.submissions where id = %s and task_id = %s",
            (submission_id, runtime_task_id),
        ).fetchone()[0] == 1
        assert connection.execute(
            "select count(*) from public.tasks where release_id = %s",
            (next_materialization["release_id"],),
        ).fetchone()[0] == 1

    with pytest.raises(psycopg.Error) as superseded:
        _as_authenticated_user(
            local_database_url,
            source["owner_id"],
            materialize_statement,
            (source["project_id"], claim["blueprint_id"]),
        )
    assert superseded.value.sqlstate == "55000"


def test_phase8_published_learner_workflow_uses_one_runtime_release(
    local_database_url, source, monkeypatch
):
    bundle = _bundle()
    plan = _persist(local_database_url, source, "phase8-e2e-plan", bundle)
    claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "phase8-e2e-blueprint",
        hashlib.sha256(b"phase8-e2e-blueprint").hexdigest(),
    )
    module = bundle["modules"][0]
    source_task = bundle["tasks"][0]
    source_deliverable = bundle["deliverables"][0]
    content = {
        "schema_version": "project_blueprint_v1",
        "project": {"id": str(source["project_id"]), "name": "Phase 8 learner workflow"},
        "overview": {
            "business_problem": {"description": "Forecast product demand."},
            "objectives": [{"description": "Improve demand forecasting."}],
            "intended_outcome": {"description": "A demand forecast."},
        },
        "source": {
            "submission_id": str(source["submission_id"]),
            "submission_version_id": str(source["version_id"]),
            "analysis_run_id": str(source["analysis_id"]),
            "evidence_manifest_id": str(source["manifest_id"]),
            "evidence_hash": source["evidence_hash"],
            "submission_content_hash": source["content_hash"],
            "plan_id": str(plan["plan_id"]),
        },
        "modules": [{
            "id": module["id"],
            "name": module["name"],
            "description": module["description"],
            "objective": module["objective"],
            "requirement_ids": module["requirement_ids"],
            "expected_outputs": module["expected_outputs"],
            "position": module["position"],
        }],
        "tasks": [{
            "id": source_task["id"],
            "module_id": source_task["module_id"],
            "title": source_task["title"],
            "description": source_task["description"],
            "objective": source_task["objective"],
            "task_type": "sql",
            "requirement_ids": source_task["requirement_ids"],
            "required_skills": [],
            "technologies": source_task["technologies"],
            "tools": source_task["tools"],
            "expected_output": source_task["expected_output"],
            "complexity": source_task["complexity"],
            "status": source_task["initial_status"],
            "position": source_task["position"],
        }],
        "dependencies": [],
        "deliverables": [{
            "id": source_deliverable["id"],
            "description": source_deliverable["description"],
            "format_type": source_deliverable["format_type"],
            "requirement_ids": source_deliverable["requirement_ids"],
            "task_ids": [source_task["id"]],
        }],
        "acceptance_criteria": [],
        "resources": {"client_provided": [], "optional_datasets": []},
    }
    _persist_blueprint(
        local_database_url, source, claim["blueprint_id"], plan["plan_id"], content=content
    )
    with psycopg.connect(local_database_url) as connection:
        content_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]

    owner = AuthenticatedUser(
        id=str(source["owner_id"]),
        email=f"{source['owner_id']}@phase5a.test",
    )
    owner_profile = UserProfile(
        id=str(source["owner_id"]),
        email=owner.email,
        role="business",
    )
    owner_client = _AuthenticatedDatabaseClient(
        local_database_url, source["owner_id"]
    )
    business_application = create_app()
    business_application.dependency_overrides[get_current_user] = lambda: owner
    business_application.dependency_overrides[get_current_profile] = (
        lambda: owner_profile
    )
    business_application.dependency_overrides[
        get_authenticated_supabase_context
    ] = lambda: AuthenticatedSupabaseContext(user=owner, client=owner_client)
    with TestClient(business_application) as business:
        approval_response = business.post(
            f"/api/projects/{source['project_id']}/blueprints/"
            f"{claim['blueprint_id']}/approval",
            json={"content_hash": content_hash},
        )
        assert approval_response.status_code == 200, approval_response.text
        approval = approval_response.json()
        publication_response = business.post(
            f"/api/projects/{source['project_id']}/blueprints/"
            f"{claim['blueprint_id']}/publication",
            json={
                "approval_id": approval["id"],
                "content_hash": content_hash,
            },
        )
        assert publication_response.status_code == 200, publication_response.text
        materialization_response = business.post(
            f"/api/projects/{source['project_id']}/blueprints/"
            f"{claim['blueprint_id']}/materialize"
        )
        assert materialization_response.status_code == 200, materialization_response.text
        materialized = materialization_response.json()
    assert materialized["status"] == "materialized"
    release_id = str(materialized["release_id"])
    with psycopg.connect(local_database_url) as connection:
        runtime_task_id = connection.execute(
            """
            select id from public.tasks
             where release_id = %s and source_blueprint_task_id = %s
            """,
            (release_id, source_task["id"]),
        ).fetchone()[0]

    learner_id = uuid4()
    with psycopg.connect(local_database_url) as connection:
        _insert_user(connection, learner_id, "learner")

    user = AuthenticatedUser(id=str(learner_id), email=f"{learner_id}@phase5a.test")
    profile = UserProfile(
        id=str(learner_id),
        email=user.email,
        role="learner",
    )
    authenticated_client = _AuthenticatedDatabaseClient(
        local_database_url, learner_id
    )
    service_client = _AuthenticatedDatabaseClient(
        local_database_url, learner_id, role="service_role"
    )
    application = create_app()
    application.dependency_overrides[get_current_user] = lambda: user
    application.dependency_overrides[get_current_profile] = lambda: profile
    application.dependency_overrides[get_authenticated_supabase_context] = lambda: (
        AuthenticatedSupabaseContext(
            user=user,
            client=authenticated_client,
        )
    )
    monkeypatch.setattr(
        "app.services.simulation_service.get_supabase_client",
        lambda: service_client,
    )
    monkeypatch.setattr(
        "app.services.submission_service.get_supabase_client",
        lambda: service_client,
    )
    monkeypatch.setattr(
        "app.services.performance_service.get_supabase_client",
        lambda: service_client,
    )

    with TestClient(application) as client:
        discovered = client.get("/api/projects/available")
        assert discovered.status_code == 200, discovered.text
        matching_project = next(
            item for item in discovered.json()
            if item["id"] == str(source["project_id"])
        )
        assert matching_project["release_id"] == release_id
        assert matching_project["blueprint_id"] == str(claim["blueprint_id"])

        listed_tasks = client.get(
            f"/api/projects/{source['project_id']}/tasks"
        )
        assert listed_tasks.status_code == 200, listed_tasks.text
        task = next(
            item for item in listed_tasks.json()
            if item["blueprint_task_key"] == str(source_task["id"])
        )
        assert task["id"] == str(runtime_task_id)
        assert task["task_type"] == "sql"
        assert task["release_id"] == release_id

        started = client.post(
            f"/api/projects/{source['project_id']}/tasks/{task['id']}/start"
        )
        assert started.status_code == 200, started.text
        simulation = started.json()
        assert simulation["release_id"] == release_id

        submitted = client.post(
            f"/api/projects/{source['project_id']}/tasks/{task['id']}/submit",
            json={"response": "SELECT 1;"},
        )
        assert submitted.status_code == 201, submitted.text
        evaluation = submitted.json()
        assert evaluation["validation_status"] == "passed", evaluation
        assert evaluation["evaluation_id"]

    with psycopg.connect(local_database_url) as connection:
        persisted = connection.execute(
            """
            select s.release_id as simulation_release_id,
                   t.release_id as task_release_id,
                   sub.simulation_id,
                   sub.task_id,
                   sub.learner_id,
                   e.submission_id,
                   e.status as evaluation_status,
                   e.deterministic_result->>'status' as evaluation_result
              from public.evaluations e
              join public.submissions sub on sub.id = e.submission_id
              join public.simulations s on s.id = sub.simulation_id
              join public.tasks t on t.id = sub.task_id
             where e.id = %s
            """,
            (evaluation["evaluation_id"],),
        ).fetchone()
        published_release_id = connection.execute(
            "select published_release_id from public.projects where id = %s",
            (source["project_id"],),
        ).fetchone()[0]

    assert persisted is not None
    assert str(published_release_id) == release_id
    assert str(persisted[0]) == release_id
    assert str(persisted[1]) == release_id
    assert str(persisted[2]) == str(simulation["simulation_id"])
    assert str(persisted[3]) == str(task["id"])
    assert str(persisted[4]) == str(learner_id)
    assert str(persisted[5]) == evaluation["submission_id"]
    assert persisted[6] == "completed"
    assert persisted[7] == "passed"


def test_phase8_stale_blueprint_cannot_be_materialized(local_database_url, source):
    plan = _persist(local_database_url, source, "phase8-stale-plan", _bundle())
    claim = _claim_blueprint(
        local_database_url,
        source,
        plan["plan_id"],
        "phase8-stale-blueprint",
        hashlib.sha256(b"phase8-stale-blueprint").hexdigest(),
    )
    _persist_blueprint(
        local_database_url, source, claim["blueprint_id"], plan["plan_id"]
    )
    with psycopg.connect(local_database_url) as connection:
        content_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]
    approval = _approve(
        local_database_url, source, claim["blueprint_id"], content_hash
    )
    _publish(
        local_database_url,
        source,
        claim["blueprint_id"],
        approval["approval_id"],
        content_hash,
    )
    _create_newer_analysis(local_database_url, source)

    with psycopg.connect(local_database_url) as connection:
        lifecycle_status = connection.execute(
            "select lifecycle_status from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]
    assert lifecycle_status == "stale"

    with pytest.raises(psycopg.Error) as stale:
        _as_authenticated_user(
            local_database_url,
            source["owner_id"],
            "select public.materialize_published_project_blueprint(%s::uuid, %s::uuid)",
            (source["project_id"], claim["blueprint_id"]),
        )
    assert stale.value.sqlstate == "55000"


def test_phase7_concurrent_approval_and_publication_are_idempotent(
    local_database_url, source
):
    _plan, claim = _phase7_blueprint(local_database_url, source, "phase7-concurrent")
    with psycopg.connect(local_database_url) as connection:
        content_hash = connection.execute(
            "select content_hash from public.project_blueprint_versions where id = %s",
            (claim["blueprint_id"],),
        ).fetchone()[0]

    request_count = 4
    barrier = Barrier(request_count)

    def approve_concurrently(_):
        barrier.wait()
        return _approve(
            local_database_url, source, claim["blueprint_id"], content_hash
        )["approval_id"]

    with ThreadPoolExecutor(max_workers=request_count) as executor:
        approval_ids = list(executor.map(approve_concurrently, range(request_count)))
    assert len(set(approval_ids)) == 1

    approval_id = approval_ids[0]
    barrier = Barrier(request_count)

    def publish_concurrently(_):
        barrier.wait()
        return _publish(
            local_database_url, source, claim["blueprint_id"],
            approval_id, content_hash,
        )["publication_id"]

    with ThreadPoolExecutor(max_workers=request_count) as executor:
        publication_ids = list(executor.map(publish_concurrently, range(request_count)))
    assert len(set(publication_ids)) == 1
