from collections import defaultdict
from math import sqrt


def obtener_recomendaciones_colaborativas(
    cursor,
    id_usuario,
    limite=6
):
    """
    Recomienda destinos usando similitud entre usuarios.

    Señales:
    - Favorito: peso 3
    - Visita: peso 1
    - Valoración positiva (4 o 5): peso según puntuación

    Requiere al menos dos destinos compartidos y dos usuarios
    similares para activar recomendaciones colaborativas.
    """

    if not id_usuario:
        return []

    interacciones = defaultdict(dict)

    # Favoritos
    cursor.execute("""
        SELECT id_usuario, id_destino
        FROM favoritos
    """)

    for fila in cursor.fetchall():
        interacciones[fila["id_usuario"]][fila["id_destino"]] = 3.0

    # Visitas
    cursor.execute("""
        SELECT id_usuario, id_destino
        FROM visitas
        GROUP BY id_usuario, id_destino
    """)

    for fila in cursor.fetchall():
        usuario = fila["id_usuario"]
        destino = fila["id_destino"]

        interacciones[usuario][destino] = max(
            interacciones[usuario].get(destino, 0),
            1.0
        )

    # Valoraciones positivas
    cursor.execute("""
        SELECT
            id_usuario,
            id_destino,
            MAX(puntuacion) AS puntuacion
        FROM valoraciones
        GROUP BY id_usuario, id_destino
    """)

    for fila in cursor.fetchall():
        if fila["puntuacion"] >= 4:
            usuario = fila["id_usuario"]
            destino = fila["id_destino"]

            interacciones[usuario][destino] = max(
                interacciones[usuario].get(destino, 0),
                float(fila["puntuacion"])
            )

    intereses_usuario = interacciones.get(id_usuario, {})

    if len(intereses_usuario) < 2:
        return []

    similares = []

    for otro_usuario, intereses_otro in interacciones.items():

        if otro_usuario == id_usuario:
            continue

        compartidos = (
            set(intereses_usuario)
            & set(intereses_otro)
        )

        if len(compartidos) < 2:
            continue

        producto = sum(
            intereses_usuario[d] * intereses_otro[d]
            for d in compartidos
        )

        norma_usuario = sqrt(sum(
            valor ** 2
            for valor in intereses_usuario.values()
        ))

        norma_otro = sqrt(sum(
            valor ** 2
            for valor in intereses_otro.values()
        ))

        if not norma_usuario or not norma_otro:
            continue

        similitud = producto / (
            norma_usuario * norma_otro
        )

        if similitud > 0:
            similares.append((
                otro_usuario,
                similitud,
                intereses_otro
            ))

    # Exigimos al menos dos usuarios similares.
    if len(similares) < 2:
        return []

    destinos_prohibidos = set(intereses_usuario)
    puntuaciones = defaultdict(float)
    usuarios_recomendadores = defaultdict(set)

    for otro_usuario, similitud, intereses_otro in similares:

        for id_destino, peso in intereses_otro.items():

            if id_destino in destinos_prohibidos:
                continue

            puntuaciones[id_destino] += similitud * peso
            usuarios_recomendadores[id_destino].add(otro_usuario)

    candidatos = [
        id_destino
        for id_destino, usuarios in usuarios_recomendadores.items()
        if len(usuarios) >= 2
    ]

    if not candidatos:
        return []

    marcadores = ", ".join(["%s"] * len(candidatos))

    cursor.execute(f"""
        SELECT *
        FROM destinos
        WHERE id_destino IN ({marcadores})
          AND COALESCE(estado, 'disponible') != 'clausurado'
    """, tuple(candidatos))

    destinos = cursor.fetchall()

    destinos.sort(
        key=lambda destino: puntuaciones.get(
            destino["id_destino"], 0
        ),
        reverse=True
    )

    return destinos[:limite]
