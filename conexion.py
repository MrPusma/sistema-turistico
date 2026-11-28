import os
import mysql.connector
from mysql.connector import Error
from dotenv import load_dotenv

load_dotenv()

# Directorio principal del proyecto
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def obtener_conexion():
    try:
        certificado_ssl = os.path.join(
            BASE_DIR,
            os.getenv("DB_SSL_CA", "certs/isrgrootx1.pem")
        )

        conexion = mysql.connector.connect(
            host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", "4000")),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME", "sistema_turistico"),

            # Seguridad SSL para TiDB Cloud
            ssl_ca=certificado_ssl,
            ssl_verify_cert=True,
            ssl_verify_identity=True
        )

        if conexion.is_connected():
            print("¡Conexión exitosa con TiDB Cloud!")
            return conexion

    except Error as error:
        print(f"Error al conectar con TiDB Cloud: {error}")
        return None