import os
from dotenv import load_dotenv
load_dotenv()

from app import create_app, db
from app.models import Car

app = create_app()

with app.app_context():
    cars = Car.query.all()
    print(f"Total cars in database: {len(cars)}")
    for car in cars:
        print(f"ID: {car.id}, Registration: {car.registration}, Brand: {car.brand}, Details: {car.details}")
