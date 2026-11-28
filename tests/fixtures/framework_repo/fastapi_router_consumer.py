from fastapi_app import router as imported_api


@imported_api.get("/imported")
def imported_handler():
    return "imported"
