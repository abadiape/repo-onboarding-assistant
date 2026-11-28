from fastapi import APIRouter as Router
from fastapi import Depends as dependency
from fastapi import FastAPI as Application

from first import Duplicate as Clash
from second import Duplicate as Clash
from services import provide as service_provider

app = Application()
router = Router()
route_prefix = "/computed"


@app.get("/health")
def health():
    return "ok"


@router.get("/items/{item_id}")
def get_item(item_id: int, service=dependency(service_provider)):
    return service


@router.get(route_prefix)
def computed_path():
    return "computed"


@router.get("/unresolved")
def unresolved_dependency(service=dependency(external_provider)):
    return service


@router.get("/ambiguous")
def ambiguous_dependency(service=dependency(Clash)):
    return service


@app.get("/body-call")
def body_dependency_call():
    return dependency(service_provider)


@unrelated.get("/not-a-route")
def similarly_named_method():
    return "not a FastAPI route"


app.include_router(router)


raise RuntimeError("The analyzer must not execute this module")
