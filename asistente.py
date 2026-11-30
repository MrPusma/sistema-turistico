import re
import time
import unicodedata

from flask import Blueprint, jsonify, request, session

from conexion import obtener_conexion


asistente_bp = Blueprint("asistente", __name__)

MAX_MENSAJE = 500
MAX_HISTORIAL = 8
INTERVALO_MENSAJES = 2
MAX_DESTINOS_RESULTADO = 8


# =====================================
# NORMALIZACIÓN DE TEXTO
# =====================================

def normalizar_texto(texto):
    texto = unicodedata.normalize(
        "NFD",
        str(texto or "").lower()
    )

    texto = "".join(
        caracter
        for caracter in texto
        if unicodedata.category(caracter) != "Mn"
    )

    texto = re.sub(r"\bcuzco\b", "cusco", texto)

    return texto


def obtener_palabras(texto):
    palabras = re.findall(
        r"[a-z0-9]+",
        normalizar_texto(texto)
    )

    resultado = set()

    for palabra in palabras:
        if palabra.endswith("s") and len(palabra) > 4:
            palabra = palabra[:-1]

        resultado.add(palabra)

    return resultado


# =====================================
# BUSCADOR DE DESTINOS
# =====================================

def obtener_catalogo_destinos(
    mensaje="",
    limite=MAX_DESTINOS_RESULTADO,
    solo_poco_conocidos=False
):
    conexion = None
    cursor = None

    try:
        conexion = obtener_conexion()

        if conexion is None:
            return None

        cursor = conexion.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id_destino,
                nombre,
                descripcion,
                ubicacion,
                categoria,
                estado,
                nivel_conocimiento
            FROM destinos
            WHERE COALESCE(estado, 'disponible') <> 'clausurado'
            ORDER BY nombre ASC
            LIMIT 500
        """)

        destinos = cursor.fetchall()

        if not destinos:
            return None

        ignoradas = {
            "de", "del", "la", "las", "el", "los",
            "en", "un", "una", "unos", "unas",
            "y", "o", "que", "me", "te", "por",
            "para", "con", "como", "es", "son",
            "al", "mi", "tu", "su", "sus",
            "quiero", "quisiera", "puedes",
            "podrias", "recomiendame", "recomendar",
            "mostrar", "muestrame", "dime",
            "destino", "destinos", "turismo",
            "turistico", "turistica", "viaje",
            "viajar", "peru", "favor"
        }

        palabras_consulta = {
            palabra
            for palabra in obtener_palabras(mensaje)
            if palabra not in ignoradas and len(palabra) > 1
        }

        consulta = normalizar_texto(mensaje)

        regiones = {
            "amazonas", "ancash", "apurimac", "arequipa",
            "ayacucho", "cajamarca", "callao", "cusco",
            "huancavelica", "huanuco", "ica", "junin",
            "libertad", "lambayeque", "lima", "loreto",
            "madre de dios", "moquegua", "pasco", "piura",
            "puno", "san martin", "tacna", "tumbes",
            "ucayali"
        }

        regiones_solicitadas = {
            region for region in regiones
            if region in consulta
        }

        equivalencias_categorias = {
            "naturaleza": ("naturaleza",),
            "cultura": ("cultura", "cultural"),
            "cultural": ("cultura", "cultural"),
            "aventura": ("aventura",),
            "playa": ("playa",),
            "arqueologico": ("arqueologico",),
            "historico": ("historico", "historica"),
            "gastronomia": ("gastronomia",)
        }

        categorias_solicitadas = set()

        for palabra, equivalencias in equivalencias_categorias.items():
            if palabra in palabras_consulta:
                categorias_solicitadas.update(equivalencias)

        resultados = []

        for destino in destinos:

            if (
                solo_poco_conocidos
                and destino.get("nivel_conocimiento") != "poco_conocido"
            ):
                continue

            nombre = str(destino.get("nombre") or "Sin nombre")[:120]
            ubicacion = str(destino.get("ubicacion") or "No especificada")[:150]
            categoria = str(destino.get("categoria") or "No especificada")[:100]
            descripcion = str(destino.get("descripcion") or "Sin descripción")[:350]

            ubicacion_normalizada = normalizar_texto(ubicacion)
            categoria_normalizada = normalizar_texto(categoria)

            # Los filtros solicitados deben cumplirse obligatoriamente.
            if regiones_solicitadas and not any(
                region in ubicacion_normalizada
                for region in regiones_solicitadas
            ):
                continue

            if categorias_solicitadas and not any(
                equivalencia in categoria_normalizada
                for equivalencia in categorias_solicitadas
            ):
                continue

            puntuacion = (
                len(palabras_consulta & obtener_palabras(nombre)) * 5
                + len(palabras_consulta & obtener_palabras(ubicacion)) * 8
                + len(palabras_consulta & obtener_palabras(categoria)) * 10
                + len(palabras_consulta & obtener_palabras(descripcion)) * 2
            )

            if categorias_solicitadas:
                puntuacion += 30

            if regiones_solicitadas:
                puntuacion += 30

            resultados.append({
                "puntuacion": puntuacion,
                "nombre": nombre,
                "ubicacion": ubicacion,
                "categoria": categoria,
                "descripcion": descripcion
            })

        resultados.sort(
            key=lambda item: (
                -item["puntuacion"],
                item["nombre"].lower()
            )
        )

        limite = max(1, min(int(limite), 20))

        coincidencias = [
            item for item in resultados
            if item["puntuacion"] > 0
        ]

        if not coincidencias:
            return None

        lineas = []

        for destino in coincidencias[:limite]:
            lineas.append(
                f"• {destino['nombre']}\n"
                f"  Ubicación: {destino['ubicacion']}\n"
                f"  Categoría: {destino['categoria']}\n"
                f"  Descripción: {destino['descripcion']}"
            )

        return "\n\n".join(lineas)

    except Exception as error:
        print("Error al buscar destinos:", error)
        return None

    finally:
        if cursor:
            cursor.close()

        if conexion:
            conexion.close()


# =====================================
# BUSCAR RESPUESTAS APROBADAS
# =====================================

def buscar_respuesta_aprobada(mensaje):

    conexion = None
    cursor = None

    try:
        conexion = obtener_conexion()

        if conexion is None:
            return None

        cursor = conexion.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                r.id_respuesta,
                r.id_intencion,
                r.pregunta_base,
                r.respuesta,
                i.nombre AS intencion
            FROM respuestas_ia r
            LEFT JOIN intenciones_ia i
                ON r.id_intencion = i.id_intencion
            WHERE r.aprobada = TRUE
        """)

        respuestas = cursor.fetchall()

        palabras_consulta = obtener_palabras(mensaje)

        ignoradas = {
            "que", "como", "donde", "cuando",
            "cual", "cuales", "quien", "quienes",
            "por", "para", "con", "sin", "del",
            "las", "los", "una", "uno", "unos",
            "unas", "de", "la", "el", "en",
            "me", "puedes", "podrias", "quiero",
            "saber", "dime", "favor", "es", "son"
        }

        palabras_consulta -= ignoradas

        if not palabras_consulta:
            return None

        mejor_respuesta = None
        mejor_puntuacion = 0

        for item in respuestas:

            pregunta_base = item["pregunta_base"] or ""
            intencion = item["intencion"] or ""

            cursor.execute("""
                SELECT palabra
                FROM sinonimos_ia
                WHERE id_intencion = %s
            """, (item.get("id_intencion"),)) if item.get("id_intencion") else None

            sinonimos = []

            if item.get("id_intencion"):
                sinonimos = [
                    fila["palabra"]
                    for fila in cursor.fetchall()
                ]

            textos = [pregunta_base, intencion] + sinonimos

            puntuacion = 0

            for texto in textos:

                texto_normalizado = normalizar_texto(texto)
                palabras_texto = obtener_palabras(texto)

                if (
                    texto_normalizado
                    and texto_normalizado in normalizar_texto(mensaje)
                ):
                    puntuacion = max(puntuacion, 100)
                    continue

                coincidencias = palabras_consulta & palabras_texto

                if coincidencias:
                    proporcion = (
                        len(coincidencias) / len(palabras_consulta)
                    )

                    puntuacion = max(
                        puntuacion,
                        proporcion * 100
                    )

            if puntuacion > mejor_puntuacion:
                mejor_puntuacion = puntuacion
                mejor_respuesta = item["respuesta"]

        # Exigimos una coincidencia suficientemente clara.
        if mejor_puntuacion >= 50:
            return mejor_respuesta

        return None

    except Exception as error:
        print("Error al buscar respuestas:", error)
        return None

    finally:
        if cursor:
            cursor.close()

        if conexion:
            conexion.close()


# =====================================
# GUARDAR PREGUNTAS DESCONOCIDAS
# =====================================

def registrar_pregunta_pendiente(mensaje):

    conexion = None
    cursor = None

    try:
        conexion = obtener_conexion()

        if conexion is None:
            return False

        cursor = conexion.cursor()

        id_usuario = session.get("id_usuario")

        if id_usuario is None:
            cursor.execute("""
                SELECT id_pregunta
                FROM preguntas_ia
                WHERE pregunta = %s
                  AND id_usuario IS NULL
                  AND estado = 'pendiente'
                LIMIT 1
            """, (mensaje,))
        else:
            cursor.execute("""
                SELECT id_pregunta
                FROM preguntas_ia
                WHERE pregunta = %s
                  AND id_usuario = %s
                  AND estado = 'pendiente'
                LIMIT 1
            """, (mensaje, id_usuario))

        if cursor.fetchone():
            return True

        cursor.execute("""
            INSERT INTO preguntas_ia (
                id_usuario,
                pregunta,
                estado
            )
            VALUES (%s, %s, 'pendiente')
        """, (id_usuario, mensaje))

        conexion.commit()

        return True

    except Exception as error:
        if conexion:
            conexion.rollback()

        print("Error al registrar pregunta pendiente:", error)
        return False

    finally:
        if cursor:
            cursor.close()

        if conexion:
            conexion.close()


# =====================================
# RESPUESTA PRINCIPAL
# =====================================

def generar_respuesta(mensaje):

    texto = normalizar_texto(mensaje)

    # Saludos b?sicos.
    saludos = {
        "hola",
        "buenos dias",
        "buenas tardes",
        "buenas noches",
        "que tal",
        "hey"
    }

    if texto.strip(" \u00bf?\u00a1!.") in saludos:
        return (
            "¡Hola! Soy el asistente turistico de Turismo Peru. "
            "Puedo ayudarte a descubrir destinos, conocer lugares "
            "y encontrar informacion para tus viajes. ¿Que te gustaria conocer?"
        )

    # Continuar una busqueda de lugares poco conocidos.
    if session.get("asistente_busqueda_poco_conocidos"):

        regiones = (
            "amazonas", "ancash", "apurimac", "arequipa",
            "ayacucho", "cajamarca", "callao", "cusco",
            "huancavelica", "huanuco", "ica", "junin",
            "libertad", "lambayeque", "lima", "loreto",
            "madre de dios", "moquegua", "pasco", "piura",
            "puno", "san martin", "tacna", "tumbes",
            "ucayali"
        )

        region = next(
            (
                r for r in regiones
                if re.search(rf"\b{re.escape(r)}\b", texto)
            ),
            None
        )

        palabras = obtener_palabras(mensaje)

        categorias = {
            "naturaleza": "naturaleza",
            "cultura": "cultura",
            "cultural": "cultura",
            "aventura": "aventura",
            "playa": "playa",
            "arqueologico": "arqueologico",
            "historico": "historico",
            "gastronomia": "gastronomia"
        }

        categoria = next(
            (
                valor for palabra, valor in categorias.items()
                if palabra in palabras
            ),
            None
        )

        filtros = [f for f in (region, categoria) if f]

        if filtros:
            session.pop("asistente_busqueda_poco_conocidos", None)

            catalogo = obtener_catalogo_destinos(
                "lugares " + " ".join(filtros),
                solo_poco_conocidos=True
            )

            if catalogo:
                return (
                    "¡Encontre destinos que coinciden con tu busqueda! "
                    "Estos son algunos lugares de nuestro catalogo:\n\n"
                    + catalogo
                    + "\n\nPuedes consultar sus fichas en nuestra seccion de destinos."
                )

            return (
                "No encontre destinos coincidentes en el catalogo para "
                + " ".join(filtros)
                + ". Puedes probar con otra region o experiencia."
            )

        return (
            "¿Podrias indicarme una region del Peru o el tipo de experiencia "
            "que prefieres? Por ejemplo: Piura, Cusco, naturaleza, cultura, "
            "aventura o playas."
        )

    # Respuestas aprobadas por el administrador.
    respuesta = buscar_respuesta_aprobada(mensaje)

    if respuesta:
        return respuesta

    # Reconocer solicitudes generales de lugares poco conocidos.
    expresiones_poco_conocidos = (
        "desconocido",
        "desconocidos",
        "poco conocido",
        "poco conocidos",
        "lugares escondidos",
        "destinos escondidos",
        "lugares ocultos",
        "destinos ocultos",
        "fuera de lo comun",
        "menos conocidos"
    )

    if any(expresion in texto for expresion in expresiones_poco_conocidos):
        session["asistente_busqueda_poco_conocidos"] = True
        return (
            "¡Claro! Puedo ayudarte a descubrir lugares poco conocidos del Peru. "
            "¿En que region te gustaria buscar? Tambien puedes indicarme que "
            "tipo de experiencia prefieres: naturaleza, cultura, aventura o playas."
        )

    # Busqueda de destinos.
    palabras_turisticas = {
        "destino", "destinos", "playa", "playas",
        "montana", "montanas", "laguna", "lagunas",
        "catarata", "cataratas", "turismo",
        "viajar", "viaje", "visitar",
        "conocer", "lugares", "lugare", "aventura",
        "naturaleza", "arqueologico", "historico",
        "restaurante", "comida", "gastronomia",
        "piura", "cusco", "lima", "arequipa",
        "puno", "ica", "tacna", "tumbes",
        "amazonas", "ancash", "cajamarca"
    }

    if obtener_palabras(mensaje) & palabras_turisticas:

        catalogo = obtener_catalogo_destinos(mensaje)

        if catalogo:
            return (
                "¡Encontre estos destinos que podrian interesarte!\n\n"
                + catalogo
                + "\n\nPuedes consultar sus fichas en nuestra seccion de destinos."
            )

    # Si no conocemos la respuesta, la enviamos a revision.
    registrada = registrar_pregunta_pendiente(mensaje)

    if registrada:
        return (
            "¡Gracias por tu pregunta! Todavia no tengo una respuesta "
            "confirmada para eso. La hemos enviado al equipo de Turismo Peru "
            "para que pueda revisarla y mejorar mis conocimientos. "
            "Mientras tanto, puedo ayudarte a buscar destinos turisticos."
        )

    return (
        "En este momento no puedo consultar mi base de conocimientos. "
        "Intentalo nuevamente dentro de un momento."
    )


# API DEL ASISTENTE
# =====================================

@asistente_bp.route("/api/asistente", methods=["POST"])
def responder_asistente():

    datos = request.get_json(silent=True)

    if not isinstance(datos, dict):
        return jsonify({
            "error": "No se recibió un mensaje válido."
        }), 400

    mensaje = datos.get("mensaje")

    if not isinstance(mensaje, str):
        return jsonify({
            "error": "Escribe un mensaje para continuar."
        }), 400

    mensaje = mensaje.strip()

    if not mensaje or len(mensaje) > MAX_MENSAJE:
        return jsonify({
            "error": "El mensaje debe tener entre 1 y 500 caracteres."
        }), 400

    ahora = time.time()
    ultimo_envio = session.get("asistente_ultimo_envio", 0)

    if ahora - ultimo_envio < INTERVALO_MENSAJES:
        return jsonify({
            "error": "Espera un momento antes de enviar otro mensaje."
        }), 429

    session["asistente_ultimo_envio"] = ahora

    try:
        respuesta = generar_respuesta(mensaje)

        if not respuesta:
            raise ValueError("Respuesta vacía")

        return jsonify({
            "respuesta": respuesta
        }), 200

    except Exception as error:
        print("Error en el asistente:", error)

        return jsonify({
            "error": (
                "El asistente tuvo un problema al responder. "
                "Inténtalo nuevamente."
            )
        }), 500