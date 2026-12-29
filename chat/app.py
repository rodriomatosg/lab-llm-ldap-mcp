import asyncio
import json
import re
import threading
import streamlit as st
from ldap3 import Server, Connection
from ldap3.utils.conv import escape_filter_chars
from ldap3.utils.dn import escape_rdn
from llama_cpp import Llama
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

LDAP_SERVIDOR = "ldap://192.168.10.10:389"
USUARIOS = "ou=users,dc=lab,dc=internal"
GRUPOS = "ou=groups,dc=lab,dc=internal"
GRUPO_PERMITIDO = "acceso-llm"
MODELO = "/home/rodrigo/modelos/Qwen3-4B-Q4_K_M.gguf"
MCP_URL = "http://192.168.10.20:8000/mcp"
MAX_MENSAJES = 10
MAX_RONDAS = 3

INSTRUCCIONES = """Eres un asistente de análisis logístico de una tienda online de Brasil (datos de Olist, 2016-2018).
Responde siempre en español, de forma clara y breve.
Para cualquier dato o cifra, usa las herramientas: nunca te inventes números.
Si ninguna herramienta sirve para la pregunta, dilo. /no_think"""

PLANTILLA_HERRAMIENTAS = """

# Tools

You may call one or more functions to assist with the user query.

You are provided with function signatures within <tools></tools> XML tags:
<tools>
{herramientas}
</tools>

For each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:
<tool_call>
{{"name": <function-name>, "arguments": <args-json-object>}}
</tool_call>"""

PATRON_LLAMADA = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)

st.set_page_config(page_title="Chat del lab", page_icon="💬")


# ---------- LDAP ----------
def comprobar_usuario(usuario, clave):
    if not usuario or not clave:
        return False, "Escribe usuario y contraseña."
    dn = f"uid={escape_rdn(usuario)},{USUARIOS}"
    conexion = Connection(Server(LDAP_SERVIDOR, connect_timeout=5), dn, clave)
    try:
        if not conexion.bind():
            return False, "Usuario o contraseña incorrectos."
        filtro = f"(&(cn={GRUPO_PERMITIDO})(memberUid={escape_filter_chars(usuario)}))"
        conexion.search(GRUPOS, filtro, attributes=["cn"])
        if not conexion.entries:
            return False, "No tienes permiso para usar el chat."
        return True, ""
    except Exception:
        return False, "No se puede contactar con el servidor LDAP."
    finally:
        conexion.unbind()


# ---------- Modelo ----------
@st.cache_resource
def cargar_modelo():
    modelo = Llama(model_path=MODELO, n_ctx=8192, verbose=False)
    return modelo, threading.Lock()


def generar(mensajes):
    llm, turno = cargar_modelo()
    with turno:
        r = llm.create_chat_completion(messages=mensajes, temperature=0.3)
    texto = r["choices"][0]["message"]["content"] or ""
    texto = re.sub(r"<think>.*?</think>", "", texto, flags=re.S)
    return re.sub(r"</?think>", "", texto).strip()


# ---------- MCP ----------
async def _usar_mcp(accion, *argumentos):
    async with streamablehttp_client(MCP_URL) as (leer, escribir, _):
        async with ClientSession(leer, escribir) as sesion:
            await sesion.initialize()
            if accion == "listar":
                return (await sesion.list_tools()).tools
            return await sesion.call_tool(*argumentos)


@st.cache_data(ttl=300)
def obtener_herramientas():
    herramientas = asyncio.run(_usar_mcp("listar"))
    return [{"type": "function",
             "function": {"name": h.name, "description": h.description, "parameters": h.inputSchema}}
            for h in herramientas]


def ejecutar_herramienta(nombre, argumentos):
    try:
        resultado = asyncio.run(_usar_mcp("llamar", nombre, argumentos))
        texto = "\n".join(b.text for b in resultado.content if hasattr(b, "text"))
        return f"Error: {texto}" if resultado.isError else texto
    except Exception as error:
        return f"Error al usar la herramienta: {error}"


def responder(historial, mostrar):
    for _ in range(MAX_RONDAS):
        texto = generar(historial)
        llamadas = PATRON_LLAMADA.findall(texto)
        if not llamadas:
            return texto
        historial.append({"role": "assistant", "content": texto})
        respuestas = []
        for bruto in llamadas:
            try:
                llamada = json.loads(bruto)
                nombre = llamada["name"]
                argumentos = llamada.get("arguments") or {}
            except (json.JSONDecodeError, KeyError, TypeError):
                respuestas.append("Error: la llamada a la herramienta no es un JSON válido.")
                continue
            mostrar(nombre, argumentos)
            respuestas.append(ejecutar_herramienta(nombre, argumentos))
        historial.append({"role": "user",
                          "content": "\n".join(f"<tool_response>\n{r}\n</tool_response>" for r in respuestas)})
    return "No he podido completar la respuesta con las herramientas disponibles."


# ---------- Login ----------
if "usuario" not in st.session_state:
    st.title("Chat del lab")
    with st.form("login"):
        usuario = st.text_input("Usuario")
        clave = st.text_input("Contraseña", type="password")
        entrar = st.form_submit_button("Entrar")
    if entrar:
        valido, error = comprobar_usuario(usuario.strip(), clave)
        if valido:
            st.session_state.usuario = usuario.strip()
            st.session_state.mensajes = []
            st.rerun()
        else:
            st.error(error)
    st.stop()

# ---------- Chat ----------
with st.sidebar:
    st.write(f"Conectado como **{st.session_state.usuario}**")
    if st.button("Nueva conversación"):
        st.session_state.mensajes = []
        st.rerun()
    if st.button("Cerrar sesión"):
        st.session_state.clear()
        st.rerun()

st.title("Chat del lab")

for m in st.session_state.mensajes:
    st.chat_message(m["role"]).write(m["content"])

if pregunta := st.chat_input("Pregunta sobre pedidos, entregas o envíos"):
    st.session_state.mensajes.append({"role": "user", "content": pregunta})
    st.chat_message("user").write(pregunta)

    sistema = INSTRUCCIONES
    try:
        herramientas = obtener_herramientas()
        lista = "\n".join(json.dumps(h, ensure_ascii=False) for h in herramientas)
        sistema += PLANTILLA_HERRAMIENTAS.format(herramientas=lista)
    except Exception:
        st.warning("No se puede contactar con el servidor MCP: responderé sin datos.")

    historial = [{"role": "system", "content": sistema}] + st.session_state.mensajes[-MAX_MENSAJES:]

    with st.chat_message("assistant"):
        with st.status("Pensando...") as estado:
            usadas = []

            def mostrar(nombre, argumentos):
                usadas.append(nombre)
                estado.update(label=f"Consultando {nombre}...")
                st.write(f"🔧 `{nombre}` {argumentos}")

            respuesta = responder(historial, mostrar)
            etiqueta = "Herramientas: " + ", ".join(usadas) if usadas else "Sin herramientas"
            estado.update(label=etiqueta, state="complete", expanded=False)
        st.write(respuesta)

    st.session_state.mensajes.append({"role": "assistant", "content": respuesta})
