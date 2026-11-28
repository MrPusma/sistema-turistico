import os
import mysql.connector
from mysql.connector import Error
from dotenv import load_dotenv

load_dotenv()


def obtener_conexion():
    try:
        conexion = mysql.connector.connect(
            host=os.getenv("DB_HOST", "localhost"),
            port=int(os.getenv("DB_PORT", "3306")),
            user=os.getenv("DB_USER", "root"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME", "sistema_turistico")
        )

        if conexion.is_connected():
            print("¡Conexión exitosa con MySQL!")
            return conexion

    except Error as error:
        print(f"Error al conectar con MySQL: {error}")
        return None