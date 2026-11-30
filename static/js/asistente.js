document.addEventListener("DOMContentLoaded", () => {
    const botonAbrir = document.getElementById("turismo-chat-toggle");
    const botonCerrar = document.getElementById("turismo-chat-close");
    const panel = document.getElementById("turismo-chat-panel");
    const formulario = document.getElementById("turismo-chat-form");
    const entrada = document.getElementById("turismo-chat-input");
    const mensajes = document.getElementById("turismo-chat-messages");
    const estado = document.getElementById("turismo-chat-status");
    const botonEnviar = document.getElementById("turismo-chat-send");

    if (!botonAbrir || !botonCerrar || !panel || !formulario) {
        return;
    }

    let historial = [];
    let enviando = false;

    function abrirChat() {
        panel.hidden = false;
        botonAbrir.setAttribute("aria-expanded", "true");
        entrada.focus();
    }

    function cerrarChat() {
        panel.hidden = true;
        botonAbrir.setAttribute("aria-expanded", "false");
        botonAbrir.focus();
    }

    function agregarMensaje(texto, tipo) {
        const elemento = document.createElement("div");

        elemento.className = "chat-message " +
            (tipo === "user" ? "user-message" : "assistant-message");

        elemento.textContent = texto;
        mensajes.appendChild(elemento);
        mensajes.scrollTop = mensajes.scrollHeight;
    }

    botonAbrir.addEventListener("click", () => {
        if (panel.hidden) {
            abrirChat();
        } else {
            cerrarChat();
        }
    });

    botonCerrar.addEventListener("click", cerrarChat);

    formulario.addEventListener("submit", async (evento) => {
        evento.preventDefault();

        if (enviando) return;

        const mensaje = entrada.value.trim();

        if (!mensaje) return;

        if (mensaje.length > 500) {
            estado.textContent = "El mensaje es demasiado largo.";
            return;
        }

        agregarMensaje(mensaje, "user");
        entrada.value = "";
        estado.textContent = "Consultando al asistente...";
        enviando = true;
        botonEnviar.disabled = true;

        try {
            const respuesta = await fetch("/api/asistente", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    mensaje: mensaje,
                    historial: historial
                })
            });

            const datos = await respuesta.json();

            if (!respuesta.ok) {
                throw new Error(
                    datos.error || "No se pudo obtener una respuesta."
                );
            }

            if (!datos.respuesta) {
                throw new Error("El asistente no devolvió una respuesta.");
            }

            agregarMensaje(datos.respuesta, "assistant");

            historial.push(
                { role: "user", content: mensaje },
                { role: "assistant", content: datos.respuesta }
            );

            historial = historial.slice(-8);
            estado.textContent = "";

        } catch (error) {
            estado.textContent = error.message ||
                "Ocurrió un problema de conexión.";
        } finally {
            enviando = false;
            botonEnviar.disabled = false;
            entrada.focus();
        }
    });

    entrada.addEventListener("keydown", (evento) => {
        if (evento.key === "Enter" && !evento.shiftKey) {
            evento.preventDefault();
            formulario.requestSubmit();
        }
    });
});
