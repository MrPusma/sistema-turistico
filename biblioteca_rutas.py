from functools import wraps

from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, session
)

from conexion import obtener_conexion

from biblioteca_conocimiento import (
    registrar_fuente,
    procesar_documento,
    revisar_fuente,
    revisar_documento,
    revisar_fragmento
)


biblioteca_bp = Blueprint("biblioteca", __name__)


# ==========================================
# PROTECCION DE ADMINISTRADORES
# ==========================================

def biblioteca_admin_requerido(funcion):

    @wraps(funcion)
    def decorador(*args, **kwargs):

        id_usuario = session.get("id_usuario")

        if not id_usuario:
            flash("Debes iniciar sesión.")
            return redirect(url_for("login"))

        conexion = obtener_conexion()

        if not conexion:
            flash("No se pudieron verificar tus permisos.")
            return redirect(url_for("inicio"))

        cursor = None

        try:
            cursor = conexion.cursor()

            cursor.execute("""
                SELECT rol
                FROM usuarios
                WHERE id_usuario = %s
            """, (id_usuario,))

            usuario = cursor.fetchone()

            if not usuario or usuario[0] != "admin":
                flash("No tienes permisos de administrador.")
                return redirect(url_for("inicio"))

        except Exception as error:
            print("Error verificando administrador:", error)
            flash("No se pudieron verificar tus permisos.")
            return redirect(url_for("inicio"))

        finally:
            if cursor:
                cursor.close()
            conexion.close()

        return funcion(*args, **kwargs)

    return decorador


# ==========================================
# PANEL DE BIBLIOTECA
# ==========================================

@biblioteca_bp.route(
    "/admin/biblioteca",
    methods=["GET", "POST"]
)
@biblioteca_admin_requerido
def administrar_biblioteca():

    if request.method == "POST":

        accion = request.form.get("accion", "").strip()

        id_admin = session.get("id_usuario")

        ancla = "#fuentes"

        try:

            if accion == "registrar_fuente":

                id_fuente = registrar_fuente(
                    institucion=request.form.get("institucion", ""),
                    titulo=request.form.get("titulo", ""),
                    url=request.form.get("url", ""),
                    tipo_fuente=request.form.get("tipo_fuente", ""),
                    licencia=request.form.get("licencia", "")
                )

                flash(
                    f"Fuente registrada correctamente. ID: {id_fuente}"
                )

                ancla = "#fuentes"

            elif accion == "procesar_documento":

                id_fuente = request.form.get(
                    "id_fuente",
                    type=int
                )

                if not id_fuente or id_fuente <= 0:
                    raise ValueError("La fuente seleccionada no es válida.")

                resultado = procesar_documento(id_fuente)

                flash(
                    "Documento procesado correctamente. "
                    f"ID: {resultado['id_documento']}. "
                    f"Fragmentos creados: {resultado['fragmentos']}. "
                    "El contenido permanece pendiente de revisión."
                )

                ancla = "#documentos"

            elif accion in (
                "aprobar_fuente",
                "rechazar_fuente"
            ):

                id_fuente = request.form.get(
                    "id_fuente",
                    type=int
                )

                decision = (
                    "aprobado"
                    if accion == "aprobar_fuente"
                    else "rechazado"
                )

                revisar_fuente(
                    id_fuente,
                    id_admin,
                    decision,
                    request.form.get("observaciones", "")
                )

                flash(f"Fuente {decision} correctamente.")
                ancla = "#fuentes"

            elif accion in (
                "aprobar_documento",
                "rechazar_documento"
            ):

                id_documento = request.form.get(
                    "id_documento",
                    type=int
                )

                decision = (
                    "aprobado"
                    if accion == "aprobar_documento"
                    else "rechazado"
                )

                revisar_documento(
                    id_documento,
                    id_admin,
                    decision,
                    request.form.get("observaciones", "")
                )

                flash(f"Documento {decision} correctamente.")
                ancla = "#documentos"

            elif accion in (
                "aprobar_fragmento",
                "rechazar_fragmento"
            ):

                id_fragmento = request.form.get(
                    "id_fragmento",
                    type=int
                )

                decision = (
                    "aprobado"
                    if accion == "aprobar_fragmento"
                    else "rechazado"
                )

                revisar_fragmento(
                    id_fragmento,
                    id_admin,
                    decision,
                    request.form.get("observaciones", "")
                )

                flash(f"Fragmento {decision} correctamente.")
                ancla = "#fragmentos"

            else:
                raise ValueError("La operación solicitada no es válida.")

        except (ValueError, PermissionError, RuntimeError) as error:

            flash(str(error))

        except Exception as error:

            print("Error en biblioteca administrativa:", error)

            flash(
                "Ocurrió un error al procesar la operación."
            )

        return redirect(
            url_for("biblioteca.administrar_biblioteca") + ancla
        )

    # ======================================
    # CARGAR INFORMACION DE LA BIBLIOTECA
    # ======================================

    conexion = obtener_conexion()

    if not conexion:

        flash("No se pudo conectar con la base de datos.")

        return render_template(
            "biblioteca_admin.html",
            fuentes=[],
            documentos=[],
            fragmentos=[],
            revisiones=[]
        )

    cursor = None

    try:

        cursor = conexion.cursor(dictionary=True)

        # FUENTES REGISTRADAS

        cursor.execute("""
            SELECT
                f.id_fuente,
                f.institucion,
                f.titulo,
                f.url,
                f.tipo_fuente,
                f.licencia,
                f.estado,
                f.fecha_registro,
                EXISTS (
                    SELECT 1
                    FROM documentos_conocimiento d
                    WHERE d.id_fuente = f.id_fuente
                ) AS tiene_documento
            FROM fuentes_conocimiento f
            ORDER BY f.fecha_registro DESC
            LIMIT 50
        """)

        fuentes = cursor.fetchall()

        # DOCUMENTOS REGISTRADOS

        cursor.execute("""
            SELECT
                d.id_documento,
                d.id_fuente,
                d.titulo,
                d.tipo_contenido,
                d.estado,
                d.fecha_extraccion,
                f.titulo AS titulo_fuente,
                CHAR_LENGTH(d.contenido) AS longitud_contenido
            FROM documentos_conocimiento d
            INNER JOIN fuentes_conocimiento f
                ON f.id_fuente = d.id_fuente
            ORDER BY d.fecha_extraccion DESC
            LIMIT 50
        """)

        documentos = cursor.fetchall()

        # FRAGMENTOS PENDIENTES

        cursor.execute("""
            SELECT
                fr.id_fragmento,
                fr.id_documento,
                fr.numero_fragmento,
                fr.contenido,
                fr.cantidad_palabras,
                fr.estado,
                d.titulo AS titulo_documento
            FROM fragmentos_conocimiento fr
            INNER JOIN documentos_conocimiento d
                ON d.id_documento = fr.id_documento
            INNER JOIN fuentes_conocimiento s
                ON s.id_fuente = d.id_fuente
            WHERE fr.estado = 'pendiente'
              AND d.estado = 'aprobado'
              AND s.estado = 'aprobada'
            ORDER BY fr.fecha_registro ASC
            LIMIT 50
        """)

        fragmentos = cursor.fetchall()

        # HISTORIAL DE REVISIONES

        cursor.execute("""
            SELECT
                r.id_revision,
                r.tipo_objeto,
                r.id_objeto,
                r.decision,
                r.observaciones,
                r.fecha_revision,
                u.nombre AS nombre_admin
            FROM revisiones_conocimiento r
            INNER JOIN usuarios u
                ON u.id_usuario = r.id_admin
            ORDER BY r.fecha_revision DESC
            LIMIT 50
        """)

        revisiones = cursor.fetchall()

        return render_template(
            "biblioteca_admin.html",
            fuentes=fuentes,
            documentos=documentos,
            fragmentos=fragmentos,
            revisiones=revisiones
        )

    except Exception as error:

        print("Error cargando biblioteca:", error)

        flash("No se pudieron cargar los datos de la biblioteca.")

        return render_template(
            "biblioteca_admin.html",
            fuentes=[],
            documentos=[],
            fragmentos=[],
            revisiones=[]
        )

    finally:

        if cursor:
            cursor.close()

        conexion.close()
