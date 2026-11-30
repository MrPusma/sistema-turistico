import hashlib
import ipaddress
import posixpath
import re
import socket
import ssl
from io import BytesIO
from urllib.parse import urljoin, urlparse, unquote

import urllib3
from bs4 import BeautifulSoup
from pypdf import PdfReader

from conexion import obtener_conexion


# ==========================================
# CONFIGURACION
# ==========================================

MAX_BYTES = 10 * 1024 * 1024
TIMEOUT = (5, 15)
MAX_REDIRECCIONES = 3

PALABRAS_POR_FRAGMENTO = 500

MAX_PAGINAS_PDF = 300
MAX_CARACTERES = 5_000_000
MAX_URL = 2048
MAX_OBSERVACIONES = 5000

USER_AGENT = "TurismoPeruKnowledgeBot/1.0"

DOMINIOS_PERMITIDOS = {
    "bibliotecadigital.bnp.gob.pe",
    "memoriaperu.bnp.gob.pe",
    "repositorio.cultura.gob.pe",
    "unesco.org",
    "www.unesco.org",
    "sernanp.gob.pe",
    "www.sernanp.gob.pe",
    "www.gob.pe",
}

RUTAS_GOB_PERMITIDAS = {
    "/institucion/mincetur",
    "/institucion/sernanp",
    "/institucion/promperu",
    "/institucion/cultura",
    "/institucion/biblioteca-nacional-del-peru",
}


# ==========================================
# NORMALIZACION
# ==========================================

def limpiar_texto(texto):
    texto = texto or ""
    texto = re.sub(r"\s+", " ", str(texto))
    return texto.strip()


def calcular_hash(texto):
    return hashlib.sha256(
        texto.encode("utf-8")
    ).hexdigest()


def dividir_fragmentos(texto):
    palabras = texto.split()
    fragmentos = []

    for inicio in range(
        0,
        len(palabras),
        PALABRAS_POR_FRAGMENTO
    ):
        bloque = palabras[
            inicio:inicio + PALABRAS_POR_FRAGMENTO
        ]

        contenido = " ".join(bloque)

        if contenido:
            fragmentos.append(contenido)

    return fragmentos


# ==========================================
# VALIDACION DE DOMINIOS Y RUTAS
# ==========================================

def dominio_permitido(host, ruta="/"):

    if not host:
        return False

    host = host.lower()

    if host not in DOMINIOS_PERMITIDOS:
        return False

    if host != "www.gob.pe":
        return True

    ruta_original = ruta or "/"

    # Decodificacion repetida para detectar
    # intentos de ocultar segmentos de ruta.
    ruta_decodificada = unquote(
        unquote(ruta_original)
    ).lower()

    if "\\" in ruta_decodificada:
        return False

    segmentos = ruta_decodificada.split("/")

    if any(
        segmento in (".", "..")
        for segmento in segmentos
    ):
        return False

    ruta_normalizada = posixpath.normpath(
        ruta_decodificada
    )

    return any(
        ruta_normalizada == permitida
        or ruta_normalizada.startswith(
            permitida + "/"
        )
        for permitida in RUTAS_GOB_PERMITIDAS
    )


# ==========================================
# RESOLUCION DNS Y VALIDACION DE IP
# ==========================================

def obtener_ips_publicas(host):

    try:
        resultados = socket.getaddrinfo(
            host,
            443,
            family=socket.AF_UNSPEC,
            type=socket.SOCK_STREAM
        )

        direcciones = sorted({
            resultado[4][0]
            for resultado in resultados
        })

        if not direcciones:
            return []

        ips_ipv4 = []

        for direccion in direcciones:

            ip = ipaddress.ip_address(direccion)

            # Rechazamos el dominio completo si
            # alguna respuesta DNS no es publica.
            if not ip.is_global:
                return []

            # La conexion HTTPS fijada utiliza IPv4.
            if isinstance(ip, ipaddress.IPv4Address):
                ips_ipv4.append(str(ip))

        return sorted(set(ips_ipv4))

    except (OSError, ValueError):
        return []


def ip_publica(host):
    return bool(
        obtener_ips_publicas(host)
    )


# ==========================================
# VALIDACION DE URL
# ==========================================

def analizar_url(url):

    if not isinstance(url, str):
        return None

    url = url.strip()

    if not url or len(url) > MAX_URL:
        return None

    if any(
        ord(caracter) < 33
        or ord(caracter) == 127
        or caracter == "\\"
        for caracter in url
    ):
        return None

    try:
        datos = urlparse(url)

        if datos.scheme.lower() != "https":
            return None

        if not datos.hostname:
            return None

        if datos.username or datos.password:
            return None

        if datos.port not in (None, 443):
            return None

        if datos.fragment:
            return None

        host = datos.hostname.lower()

        if host.endswith("."):
            return None

        host.encode("ascii")

        if not dominio_permitido(
            host,
            datos.path
        ):
            return None

        return datos, host

    except (ValueError, TypeError, UnicodeError):
        return None


def validar_url(url):

    resultado = analizar_url(url)

    if not resultado:
        return False

    _, host = resultado

    return ip_publica(host)


# ==========================================
# DESCARGA HTTPS CON IP FIJADA
# ==========================================

def descargar_documento(url):

    actual = url

    for intento in range(
        MAX_REDIRECCIONES + 1
    ):

        resultado = analizar_url(actual)

        if not resultado:
            raise ValueError(
                "URL no permitida o destino no seguro."
            )

        datos_url, host = resultado

        ips = obtener_ips_publicas(host)

        if not ips:
            raise ValueError(
                "El dominio no tiene una IP IPv4 publica segura."
            )

        ip_destino = ips[0]

        pool = urllib3.HTTPSConnectionPool(
            host=ip_destino,
            port=443,
            assert_hostname=host,
            server_hostname=host,
            cert_reqs="CERT_REQUIRED",
            ssl_context=ssl.create_default_context(),
            timeout=urllib3.Timeout(
                connect=TIMEOUT[0],
                read=TIMEOUT[1]
            ),
            maxsize=1
        )

        respuesta = None

        try:

            ruta = datos_url.path or "/"

            if datos_url.query:
                ruta += "?" + datos_url.query

            respuesta = pool.request(
                "GET",
                ruta,
                headers={
                    "Host": host,
                    "User-Agent": USER_AGENT
                },
                preload_content=False,
                redirect=False,
                retries=False
            )

            if respuesta.status in (
                301,
                302,
                303,
                307,
                308
            ):

                destino = respuesta.headers.get(
                    "Location"
                )

                if not destino:
                    raise ValueError(
                        "Redireccion sin destino."
                    )

                actual = urljoin(
                    actual,
                    destino
                )

                continue

            if respuesta.status != 200:
                raise ValueError(
                    "El servidor devolvio un estado HTTP no valido: "
                    + str(respuesta.status)
                )

            tipo = respuesta.headers.get(
                "Content-Type",
                ""
            ).lower().split(";")[0].strip()

            if tipo not in (
                "text/html",
                "application/pdf"
            ):
                raise ValueError(
                    "Solo se admiten documentos HTML y PDF."
                )

            longitud = respuesta.headers.get(
                "Content-Length"
            )

            if longitud:

                try:
                    longitud = int(longitud)
                except (TypeError, ValueError):
                    raise ValueError(
                        "Longitud de documento invalida."
                    )

                if longitud < 0 or longitud > MAX_BYTES:
                    raise ValueError(
                        "El documento supera el limite de 10 MB."
                    )

            contenido = bytearray()

            for bloque in respuesta.stream(
                amt=65536,
                decode_content=True
            ):

                if not bloque:
                    continue

                contenido.extend(bloque)

                if len(contenido) > MAX_BYTES:
                    raise ValueError(
                        "El documento supera el limite de 10 MB."
                    )

            datos = bytes(contenido)

            if tipo == "application/pdf":

                if b"%PDF-" not in datos[:1024]:
                    raise ValueError(
                        "El archivo no contiene una firma PDF valida."
                    )

            return datos, tipo, actual

        finally:

            if respuesta is not None:
                respuesta.close()

            pool.close()

    raise ValueError(
        "Demasiadas redirecciones."
    )


# ==========================================
# EXTRACCION HTML
# ==========================================

def extraer_html(contenido):

    soup = BeautifulSoup(
        contenido,
        "html.parser"
    )

    for elemento in soup([
        "script",
        "style",
        "nav",
        "footer",
        "header",
        "noscript",
        "iframe",
        "svg",
        "form"
    ]):
        elemento.decompose()

    titulo = ""

    if soup.title:
        titulo = limpiar_texto(
            soup.title.get_text(" ")
        )

    cuerpo = (
        soup.find("main")
        or soup.body
        or soup
    )

    texto = limpiar_texto(
        cuerpo.get_text(
            " ",
            strip=True
        )
    )

    if len(texto) > MAX_CARACTERES:
        raise ValueError(
            "El documento HTML supera el limite de texto permitido."
        )

    return titulo, texto


# ==========================================
# EXTRACCION PDF
# ==========================================

def extraer_pdf(contenido):

    if (
        not contenido
        or b"%PDF-" not in contenido[:1024]
    ):
        raise ValueError(
            "El archivo no es un PDF valido."
        )

    try:

        lector = PdfReader(
            BytesIO(contenido)
        )

        if lector.is_encrypted:
            raise ValueError(
                "No se admiten PDF protegidos con contrasena."
            )

        if len(lector.pages) > MAX_PAGINAS_PDF:
            raise ValueError(
                "El PDF supera el limite de 300 paginas."
            )

        paginas = []
        total_caracteres = 0

        for pagina in lector.pages:

            texto = pagina.extract_text() or ""

            total_caracteres += len(texto)

            if total_caracteres > MAX_CARACTERES:
                raise ValueError(
                    "El PDF supera el limite de texto permitido."
                )

            if texto.strip():
                paginas.append(texto)

        return limpiar_texto(
            " ".join(paginas)
        )

    except ValueError:
        raise

    except Exception as error:
        raise ValueError(
            "No se pudo leer el contenido del PDF."
        ) from error


# ==========================================
# REGISTRO DE FUENTES
# ==========================================

def registrar_fuente(
    institucion,
    titulo,
    url,
    tipo_fuente,
    licencia=None
):

    institucion = limpiar_texto(institucion)
    titulo = limpiar_texto(titulo)
    tipo_fuente = limpiar_texto(tipo_fuente)
    licencia = limpiar_texto(licencia)

    if not institucion or not titulo:
        raise ValueError(
            "La institucion y el titulo son obligatorios."
        )

    if len(institucion) > 255:
        raise ValueError(
            "El nombre de la institucion supera los 255 caracteres."
        )

    if len(titulo) > 500:
        raise ValueError(
            "El titulo supera los 500 caracteres."
        )

    if not tipo_fuente or len(tipo_fuente) > 50:
        raise ValueError(
            "El tipo de fuente es obligatorio y admite hasta 50 caracteres."
        )

    if not url or not validar_url(url):
        raise ValueError(
            "La URL no pertenece a un dominio permitido."
        )

    url = url.strip()

    if not licencia:
        raise ValueError(
            "Debes indicar la licencia o condicion de uso."
        )

    if len(licencia) > 255:
        raise ValueError(
            "La informacion de licencia supera los 255 caracteres."
        )

    # La licencia declarada no demuestra autorizacion.
    # Su validez debe ser comprobada por un administrador.

    conexion = obtener_conexion()

    if not conexion:
        raise RuntimeError(
            "No se pudo conectar a TiDB."
        )

    cursor = conexion.cursor()

    try:

        cursor.execute("""
            SELECT id_fuente
            FROM fuentes_conocimiento
            WHERE url = %s
            LIMIT 1
        """, (url,))

        existente = cursor.fetchone()

        if existente:
            return existente[0]

        cursor.execute("""
            INSERT INTO fuentes_conocimiento (
                institucion,
                titulo,
                url,
                tipo_fuente,
                licencia,
                estado
            )
            VALUES (%s, %s, %s, %s, %s, 'pendiente')
        """, (
            institucion,
            titulo,
            url,
            tipo_fuente,
            licencia
        ))

        conexion.commit()

        return cursor.lastrowid

    except Exception:

        conexion.rollback()
        raise

    finally:

        cursor.close()
        conexion.close()


# ==========================================
# PROCESAMIENTO DE DOCUMENTOS
# ==========================================

def procesar_documento(id_fuente):

    conexion = obtener_conexion()

    if not conexion:
        raise RuntimeError(
            "No se pudo conectar a TiDB."
        )

    cursor = conexion.cursor(
        dictionary=True
    )

    try:

        cursor.execute("""
            SELECT *
            FROM fuentes_conocimiento
            WHERE id_fuente = %s
        """, (id_fuente,))

        fuente = cursor.fetchone()

        if not fuente:
            raise ValueError(
                "La fuente no existe."
            )

        if fuente["estado"] != "aprobada":
            raise ValueError(
                "La fuente debe ser aprobada antes de descargarla."
            )

    finally:

        cursor.close()
        conexion.close()

    contenido, tipo, url_final = descargar_documento(
        fuente["url"]
    )

    if tipo == "application/pdf":

        texto = extraer_pdf(contenido)

        tipo_contenido = "pdf"
        titulo_documento = fuente["titulo"]

    else:

        titulo_documento, texto = extraer_html(
            contenido
        )

        tipo_contenido = "html"

        if not titulo_documento:
            titulo_documento = fuente["titulo"]

    texto = limpiar_texto(texto)

    if len(texto) < 100:
        raise ValueError(
            "El documento contiene muy poco texto util."
        )

    hash_documento = calcular_hash(texto)

    fragmentos = dividir_fragmentos(texto)

    conexion = obtener_conexion()

    if not conexion:
        raise RuntimeError(
            "No se pudo conectar a TiDB."
        )

    cursor = conexion.cursor(
        dictionary=True
    )

    try:

        # Volvemos a comprobar el estado de la fuente
        # dentro de la transaccion de registro.
        cursor.execute("""
            SELECT id_fuente, estado
            FROM fuentes_conocimiento
            WHERE id_fuente = %s
            FOR UPDATE
        """, (id_fuente,))

        fuente_actual = cursor.fetchone()

        if (
            not fuente_actual
            or fuente_actual["estado"] != "aprobada"
        ):
            raise ValueError(
                "La fuente dejo de estar aprobada."
            )

        cursor.execute("""
            SELECT id_documento
            FROM documentos_conocimiento
            WHERE hash_contenido = %s
            LIMIT 1
        """, (hash_documento,))

        if cursor.fetchone():
            raise ValueError(
                "Este documento ya fue registrado."
            )

        cursor.execute("""
            INSERT INTO documentos_conocimiento (
                id_fuente,
                titulo,
                contenido,
                tipo_contenido,
                hash_contenido,
                estado
            )
            VALUES (%s, %s, %s, %s, %s, 'pendiente')
        """, (
            id_fuente,
            titulo_documento,
            texto,
            tipo_contenido,
            hash_documento
        ))

        id_documento = cursor.lastrowid

        for numero, fragmento in enumerate(
            fragmentos,
            start=1
        ):

            cursor.execute("""
                INSERT INTO fragmentos_conocimiento (
                    id_documento,
                    numero_fragmento,
                    contenido,
                    cantidad_palabras,
                    estado
                )
                VALUES (%s, %s, %s, %s, 'pendiente')
            """, (
                id_documento,
                numero,
                fragmento,
                len(fragmento.split())
            ))

        conexion.commit()

        return {
            "id_documento": id_documento,
            "fragmentos": len(fragmentos),
            "estado": "pendiente",
            "url_final": url_final
        }

    except Exception:

        conexion.rollback()
        raise

    finally:

        cursor.close()
        conexion.close()


# ==========================================
# REVISIONES Y AUDITORIA
# ==========================================

def _validar_administrador(cursor, id_admin):

    if not isinstance(id_admin, int) or id_admin <= 0:
        raise ValueError(
            "Identificador de administrador invalido."
        )

    cursor.execute("""
        SELECT id_usuario, rol
        FROM usuarios
        WHERE id_usuario = %s
        FOR UPDATE
    """, (id_admin,))

    administrador = cursor.fetchone()

    if (
        not administrador
        or administrador["rol"] != "admin"
    ):
        raise PermissionError(
            "El usuario no tiene permisos de administrador."
        )


def _registrar_revision(
    tipo_objeto,
    id_objeto,
    id_admin,
    decision,
    observaciones=None
):

    tipos = {
        "fuente": {
            "tabla": "fuentes_conocimiento",
            "columna": "id_fuente",
            "estado_aprobado": "aprobada",
            "estado_rechazado": "rechazada"
        },
        "documento": {
            "tabla": "documentos_conocimiento",
            "columna": "id_documento",
            "estado_aprobado": "aprobado",
            "estado_rechazado": "rechazado"
        },
        "fragmento": {
            "tabla": "fragmentos_conocimiento",
            "columna": "id_fragmento",
            "estado_aprobado": "aprobado",
            "estado_rechazado": "rechazado"
        }
    }

    if tipo_objeto not in tipos:
        raise ValueError(
            "Tipo de objeto no permitido."
        )

    if decision not in ("aprobado", "rechazado"):
        raise ValueError(
            "La decision debe ser aprobado o rechazado."
        )

    if not isinstance(id_objeto, int) or id_objeto <= 0:
        raise ValueError(
            "Identificador de objeto invalido."
        )

    observaciones = limpiar_texto(observaciones)

    if len(observaciones) > MAX_OBSERVACIONES:
        raise ValueError(
            "Las observaciones superan el limite permitido."
        )

    configuracion = tipos[tipo_objeto]

    estado_final = (
        configuracion["estado_aprobado"]
        if decision == "aprobado"
        else configuracion["estado_rechazado"]
    )

    conexion = obtener_conexion()

    if not conexion:
        raise RuntimeError(
            "No se pudo conectar a TiDB."
        )

    cursor = conexion.cursor(
        dictionary=True
    )

    try:

        _validar_administrador(
            cursor,
            id_admin
        )

        tabla = configuracion["tabla"]
        columna = configuracion["columna"]

        cursor.execute(
            f"""
            SELECT *
            FROM {tabla}
            WHERE {columna} = %s
            FOR UPDATE
            """,
            (id_objeto,)
        )

        objeto = cursor.fetchone()

        if not objeto:
            raise ValueError(
                "El elemento que intentas revisar no existe."
            )

        if objeto["estado"] != "pendiente":
            raise ValueError(
                "Solo se pueden revisar elementos pendientes."
            )

        # No se aprueba un documento si su fuente
        # ya no esta aprobada.
        if (
            tipo_objeto == "documento"
            and decision == "aprobado"
        ):

            cursor.execute("""
                SELECT f.estado
                FROM documentos_conocimiento d
                INNER JOIN fuentes_conocimiento f
                    ON f.id_fuente = d.id_fuente
                WHERE d.id_documento = %s
            """, (id_objeto,))

            relacion = cursor.fetchone()

            if (
                not relacion
                or relacion["estado"] != "aprobada"
            ):
                raise ValueError(
                    "La fuente del documento debe estar aprobada."
                )

        # No se aprueba un fragmento si su documento
        # o su fuente no estan aprobados.
        if (
            tipo_objeto == "fragmento"
            and decision == "aprobado"
        ):

            cursor.execute("""
                SELECT
                    d.estado AS estado_documento,
                    f.estado AS estado_fuente
                FROM fragmentos_conocimiento fr
                INNER JOIN documentos_conocimiento d
                    ON d.id_documento = fr.id_documento
                INNER JOIN fuentes_conocimiento f
                    ON f.id_fuente = d.id_fuente
                WHERE fr.id_fragmento = %s
            """, (id_objeto,))

            relacion = cursor.fetchone()

            if (
                not relacion
                or relacion["estado_documento"] != "aprobado"
                or relacion["estado_fuente"] != "aprobada"
            ):
                raise ValueError(
                    "El documento y la fuente deben estar aprobados."
                )

        if tipo_objeto == "documento":

            cursor.execute("""
                UPDATE documentos_conocimiento
                SET estado = %s,
                    fecha_revision = CURRENT_TIMESTAMP
                WHERE id_documento = %s
            """, (
                estado_final,
                id_objeto
            ))

        elif tipo_objeto == "fuente":

            cursor.execute("""
                UPDATE fuentes_conocimiento
                SET estado = %s
                WHERE id_fuente = %s
            """, (
                estado_final,
                id_objeto
            ))

        else:

            cursor.execute("""
                UPDATE fragmentos_conocimiento
                SET estado = %s
                WHERE id_fragmento = %s
            """, (
                estado_final,
                id_objeto
            ))

        cursor.execute("""
            INSERT INTO revisiones_conocimiento (
                tipo_objeto,
                id_objeto,
                id_admin,
                decision,
                observaciones
            )
            VALUES (%s, %s, %s, %s, %s)
        """, (
            tipo_objeto,
            id_objeto,
            id_admin,
            decision,
            observaciones or None
        ))

        conexion.commit()

        return {
            "tipo_objeto": tipo_objeto,
            "id_objeto": id_objeto,
            "id_admin": id_admin,
            "decision": decision,
            "estado": estado_final
        }

    except Exception:

        conexion.rollback()
        raise

    finally:

        cursor.close()
        conexion.close()


# ==========================================
# FUNCIONES PUBLICAS DE REVISION
# ==========================================

def revisar_fuente(
    id_fuente,
    id_admin,
    decision,
    observaciones=None
):

    return _registrar_revision(
        "fuente",
        id_fuente,
        id_admin,
        decision,
        observaciones
    )


def revisar_documento(
    id_documento,
    id_admin,
    decision,
    observaciones=None
):

    return _registrar_revision(
        "documento",
        id_documento,
        id_admin,
        decision,
        observaciones
    )


def revisar_fragmento(
    id_fragmento,
    id_admin,
    decision,
    observaciones=None
):

    return _registrar_revision(
        "fragmento",
        id_fragmento,
        id_admin,
        decision,
        observaciones
    )


# ==========================================
# BUSQUEDA DE FRAGMENTOS APROBADOS
# ==========================================

def buscar_fragmentos_aprobados(
    pregunta,
    limite=10
):

    pregunta = limpiar_texto(pregunta).lower()

    if not pregunta:
        return []

    if len(pregunta) > 500:
        raise ValueError(
            "La pregunta supera los 500 caracteres."
        )

    if (
        not isinstance(limite, int)
        or limite < 1
        or limite > 50
    ):
        raise ValueError(
            "El limite debe estar entre 1 y 50."
        )

    palabras = set(
        re.findall(r"[a-zA-ZáéíóúÁÉÍÓÚñÑüÜ0-9]+", pregunta)
    )

    palabras_ignorar = {
        "que", "qué", "como", "cómo", "donde", "dónde",
        "cuando", "cuándo", "cual", "cuál", "quien",
        "quién", "para", "por", "con", "sin", "una",
        "uno", "unos", "unas", "los", "las", "del",
        "de", "la", "el", "en", "y", "o", "es", "son",
        "un", "al", "me", "mi", "sobre"
    }

    palabras = palabras - palabras_ignorar

    if not palabras:
        return []

    conexion = obtener_conexion()

    if not conexion:
        raise RuntimeError(
            "No se pudo conectar a TiDB."
        )

    cursor = conexion.cursor(
        dictionary=True
    )

    try:

        cursor.execute("""
            SELECT
                fr.id_fragmento,
                fr.contenido,
                fr.cantidad_palabras,
                d.id_documento,
                d.titulo AS titulo_documento,
                f.id_fuente,
                f.institucion,
                f.titulo AS titulo_fuente,
                f.url,
                f.licencia
            FROM fragmentos_conocimiento fr
            INNER JOIN documentos_conocimiento d
                ON d.id_documento = fr.id_documento
            INNER JOIN fuentes_conocimiento f
                ON f.id_fuente = d.id_fuente
            WHERE fr.estado = 'aprobado'
              AND d.estado = 'aprobado'
              AND f.estado = 'aprobada'
            ORDER BY fr.id_fragmento DESC
            LIMIT 1000
        """)

        resultados = cursor.fetchall()

        candidatos = []

        for fila in resultados:

            contenido = fila["contenido"].lower()

            palabras_fragmento = set(
                re.findall(
                    r"[a-zA-ZáéíóúÁÉÍÓÚñÑüÜ0-9]+",
                    contenido
                )
            )

            coincidencias = palabras.intersection(
                palabras_fragmento
            )

            if not coincidencias:
                continue

            puntuacion = (
                len(coincidencias) / len(palabras)
            ) * 100

            if puntuacion < 30:
                continue

            fila["puntuacion"] = round(
                puntuacion,
                2
            )

            candidatos.append(fila)

        candidatos.sort(
            key=lambda elemento: elemento["puntuacion"],
            reverse=True
        )

        return candidatos[:limite]

    finally:

        cursor.close()
        conexion.close()