# 🇵🇪 Sistema Turístico del Perú

Sistema web desarrollado para consultar y gestionar destinos turísticos del Perú.

## 📌 Descripción

El Sistema Turístico del Perú permite a los usuarios explorar destinos turísticos, consultar información y gestionar sus lugares favoritos. También cuenta con un panel administrativo para gestionar los destinos y sus contenidos.

## 🛠️ Tecnologías utilizadas

- **Python**
- **Flask**
- **MySQL**
- **HTML5**
- **CSS3**
- **JavaScript**

## ✨ Funcionalidades principales

### 👤 Usuarios
- Registro de usuarios.
- Inicio y cierre de sesión.
- Exploración y búsqueda de destinos turísticos.
- Consulta de información detallada de cada destino.
- Gestión de destinos favoritos.
- Valoración de destinos turísticos.
- Galería de imágenes.

### 🔐 Administración
- Panel de administración.
- Registro de nuevos destinos.
- Edición de destinos existentes.
- Eliminación de destinos.
- Gestión de imágenes.
- Administración de la información turística.

## 📂 Estructura del proyecto

```text
sistema_turistico/
│
├── app.py
├── conexion.py
├── requirements.txt
├── .env
├── .gitignore
│
├── templates/
│   ├── admin.html
│   ├── destino_detalle.html
│   ├── destinos.html
│   ├── favoritos.html
│   ├── index.html
│   ├── login.html
│   └── registro.html
│
└── static/
    ├── css/
    └── img/
```

## ⚙️ Instalación y ejecución

1. Clonar el repositorio:

```bash
git clone https://github.com/MrPusma/sistema-turistico.git
```

2. Entrar a la carpeta:

```bash
cd sistema-turistico
```

3. Crear un entorno virtual:

```bash
python -m venv venv
```

4. Activar el entorno virtual en Windows:

```bash
venv\Scripts\activate
```

5. Instalar las dependencias:

```bash
pip install -r requirements.txt
```

6. Configurar las variables de entorno en un archivo `.env`:

```env
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=
DB_NAME=sistema_turistico
SECRET_KEY=
```

7. Asegurarse de tener MySQL instalado y la base de datos configurada.

8. Ejecutar la aplicación:

```bash
python app.py
```

9. Abrir en el navegador:

```text
http://127.0.0.1:5000/
```

## 🔒 Seguridad

Las credenciales y claves privadas se configuran mediante variables de entorno. El archivo `.env` no debe publicarse en GitHub.

## 👨‍💻 Autor

**MrPusma**

Desarrollado como proyecto de sistema de gestión y consulta de destinos turísticos del Perú.