from app import app
from ot_monitoring import register_ot_routes

register_ot_routes(app)

# Vercel Python serverless entry point
