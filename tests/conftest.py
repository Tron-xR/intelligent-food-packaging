import os

os.environ["FOOD_PACKAGING_DB"] = ":memory:"
os.environ.pop("FOOD_PACKAGING_API_KEY", None)
os.environ.pop("FOOD_PACKAGING_UI_PASSWORD", None)
