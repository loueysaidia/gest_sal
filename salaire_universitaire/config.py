import os

class Config:
    SECRET_KEY = 'salaire_univ_guelma_2026_secret_key'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///database.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False