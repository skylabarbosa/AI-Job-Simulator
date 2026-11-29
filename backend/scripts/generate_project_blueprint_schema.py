import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.schemas.project_blueprints import project_blueprint_output_json_schema


schema_path = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "schemas"
    / "project_blueprint_v1.schema.json"
)
schema_path.write_text(
    json.dumps(project_blueprint_output_json_schema(), indent=2) + "\n",
    encoding="utf-8",
)
