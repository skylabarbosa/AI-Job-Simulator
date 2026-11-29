from fastapi import APIRouter

from app.api.routes.auth import router as auth_router
from app.api.routes.health import router as health_router
from app.api.routes.projects import router as projects_router
from app.api.routes.datasets import router as datasets_router
from app.api.routes.blueprints import router as blueprints_router
from app.api.routes.simulations import router as simulations_router
from app.api.routes.submissions import router as submissions_router
from app.api.routes.performance import router as performance_router
from app.api.routes.learner import router as learner_router
from app.api.routes.adaptive import router as adaptive_router
from app.api.routes.client_submissions import router as client_submissions_router
from app.api.routes.requirement_extractions import router as requirement_extractions_router
from app.api.routes.requirement_analyses import router as requirement_analyses_router
from app.api.routes.requirement_baselines import router as requirement_baselines_router
from app.api.routes.project_planning import router as project_planning_router
from app.api.routes.project_blueprints import router as project_blueprints_router
from app.api.routes.learner_blueprints import router as learner_blueprints_router
from app.api.routes.client_chat import router as client_chat_router
from app.api.routes.project_manager import router as project_manager_router
from app.api.routes.learner_client_agent import router as learner_client_agent_router
from app.api.routes.business_workspace import router as business_workspace_router


api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(health_router)
api_router.include_router(projects_router)
api_router.include_router(datasets_router)
api_router.include_router(blueprints_router)
api_router.include_router(simulations_router)
api_router.include_router(submissions_router)
api_router.include_router(performance_router)
api_router.include_router(learner_router)
api_router.include_router(adaptive_router)
api_router.include_router(client_submissions_router)
api_router.include_router(requirement_extractions_router)
api_router.include_router(requirement_analyses_router)
api_router.include_router(requirement_baselines_router)
api_router.include_router(project_planning_router)
api_router.include_router(project_blueprints_router)
api_router.include_router(learner_blueprints_router)
api_router.include_router(client_chat_router)
api_router.include_router(project_manager_router)
api_router.include_router(learner_client_agent_router)
api_router.include_router(business_workspace_router)
