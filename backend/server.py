from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import socketio

try:
    from .database import database_client, using_postgres
except ImportError:
    from database import database_client, using_postgres

try:
    from .realtime import sio
    from .routes.purchaseroutes import router as purchaseroutes
    from .routes.reportroutes import router as reportroutes
    from .routes.salesroutes import router as salesroutes
    from .routes.settingsroutes import router as settingsroutes
    from .routes.stockroutes import router as stockroutes
    from .routes.stockmanagementroutes import router as stockmanagementroutes
    from .routes.usersroutes import router as usersroutes
except ImportError:
    from realtime import sio
    from routes.purchaseroutes import router as purchaseroutes
    from routes.reportroutes import router as reportroutes
    from routes.salesroutes import router as salesroutes
    from routes.settingsroutes import router as settingsroutes
    from routes.stockroutes import router as stockroutes
    from routes.stockmanagementroutes import router as stockmanagementroutes
    from routes.usersroutes import router as usersroutes

http_app = FastAPI()

http_app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

http_app.include_router(usersroutes)
http_app.include_router(stockroutes)
http_app.include_router(stockmanagementroutes)
http_app.include_router(salesroutes)
http_app.include_router(purchaseroutes)
http_app.include_router(settingsroutes)
http_app.include_router(reportroutes)


@http_app.get("/")
def health_check():
    return {"status": "ok"}


@http_app.get("/health/database")
def database_health_check():
    with database_client() as client:
        cursor = client.cursor()
        cursor.execute("SELECT 1")
        row = cursor.fetchone()
    if row is None or int(row[0]) != 1:
        raise RuntimeError("Database health check failed")
    return {
        "status": "ok",
        "database": "postgresql" if using_postgres() else "sqlite",
    }


app = socketio.ASGIApp(sio, http_app)