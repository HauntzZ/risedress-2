from app import app

# Vercel Python serverless entry point

from weekly_performance import register_weekly_performance

register_weekly_performance(app)
