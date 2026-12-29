# Laboratorio: LLM local + LDAP + MCP

Chat web con un **modelo de lenguaje que se ejecuta en local**, sin GPU ni servicios en la nube. Se entra con usuarios de un directorio **LDAP**, y el modelo responde preguntas de logística consultando una base de datos **PostgreSQL** a través de un servidor **MCP** (Model Context Protocol).

Todo funciona en cuatro máquinas virtuales de Hyper-V, detrás de un firewall pfSense.

![El modelo elige la herramienta retrasos_por_estado y responde con datos reales](docs/01-retrasos.png)

## Qué hace

- **Login con LDAP:** solo entran los usuarios del dominio `lab.internal` que pertenecen al grupo `acceso-llm`.
- **LLM local en CPU:** Qwen3 4B cuantizado (GGUF, Q4_K_M) con `llama-cpp-python`, a unos 15 tokens por segundo en las pruebas.
- **Herramientas MCP:** el modelo decide qué herramienta usar y con qué parámetros. El servidor MCP ejecuta consultas SQL escritas a mano, parametrizadas y de solo lectura.
- **Datos reales:** unos 100.000 pedidos del e-commerce brasileño Olist (2016-2018).
- **Seguridad por capas:** firewall, HTTPS, control de acceso por grupo y usuario de base de datos de solo lectura.

## Arquitectura

```mermaid
flowchart TB
    U["Navegador<br/>(Windows con Hyper-V)"] -->|IP WAN| P["pfSense<br/>Firewall y NAT"]
    subgraph LAN["LAB-LAN · 192.168.10.0/24"]
        L["VM llm · .30<br/>Chat Streamlit + Qwen3 4B"]
        D["VM ldap · .10<br/>OpenLDAP + LAM"]
        M["VM mcp · .20<br/>Servidor MCP + PostgreSQL"]
        L -->|"Login · 389"| D
        L -->|"Herramientas MCP · 8000"| M
    end
    P -->|HTTPS 8501| L
```

| VM | IP | Software | RAM |
|---|---|---|---|
| `pfSense` | WAN por DHCP · LAN `192.168.10.1` | pfSense CE 2.9 | 2 GB |
| `ldap` | `192.168.10.10` | Ubuntu Server 26.04, OpenLDAP, LDAP Account Manager | 2 GB |
| `mcp` | `192.168.10.20` | Ubuntu Server 26.04, PostgreSQL 18, servidor MCP en Python | 3 GB |
| `llm` | `192.168.10.30` | Ubuntu Server 26.04, Streamlit, llama-cpp-python, Qwen3 4B | 6 GB |

La WAN de pfSense está en el *Default Switch* de Hyper-V, y las cuatro VM comparten un switch privado, `LAB-LAN`. Desde el equipo anfitrión solo se llega al laboratorio a través de pfSense.

## Cómo se responde una pregunta

1. El usuario abre `https://<IP WAN de pfSense>:8501`, y pfSense lo redirige a la VM `llm`.
2. La web comprueba la contraseña haciendo un *bind* en OpenLDAP con las credenciales del usuario, y que pertenece al grupo `acceso-llm`.
3. Pide al servidor MCP la lista de herramientas (`tools/list`) y se la pasa al modelo en el formato de *tool calling* de Qwen (`<tools>` y `<tool_call>`).
4. Si el modelo necesita datos, escribe una llamada. La web la ejecuta en el servidor MCP (`tools/call`) y le devuelve el resultado entre `<tool_response>`, hasta tres veces por pregunta.
5. El modelo redacta la respuesta, y la web muestra qué herramientas ha usado y con qué parámetros.

## Herramientas MCP

| Herramienta | Parámetros | Qué devuelve |
|---|---|---|
| `retrasos_por_estado` | `limite` | Estados de Brasil ordenados por porcentaje de pedidos entregados con retraso |
| `resumen_entregas` | `estado` y `anio`, opcionales | Pedidos entregados, porcentaje con retraso y días medios de entrega |
| `coste_envio_medio` | `agrupar_por` (`categoria` o `estado`), `limite` | Flete y precio medios por categoría de producto o por estado |
| `estado_pedido` | `order_id` | Estado, fechas, destino y si llegó con retraso |

El modelo nunca escribe SQL: elige una herramienta y rellena sus parámetros. Las consultas usan parámetros (`%s`), los valores se acotan (por ejemplo, `limite` entre 1 y 27) y, cuando hay que elegir una columna, sale de una lista fija.

## Capturas

**Filtros combinados** (`resumen_entregas` con estado y año):

![Tiempo medio de entrega y porcentaje de retrasos en São Paulo en 2018](docs/02-resumen-sp.png)

**Costes de envío** (`coste_envio_medio`):

![Las tres categorías de producto con el envío más caro](docs/03-coste-envio.png)

**Un pedido concreto** (`estado_pedido`), con un error de interpretación comentado en [Resultados](#resultados):

![Estado de un pedido concreto](docs/04-pedido.png)

**Diagrama de la base de datos**, generado con ERAlchemy:

![Diagrama entidad-relación de la base de datos de Olist](docs/olist.png)

## Seguridad

| Capa | Medida |
|---|---|
| pfSense, WAN | Solo se admiten conexiones desde la red del anfitrión a los puertos 443 (pfSense), 8501 (chat), 8443 (LAM) y 2222-2224 (SSH a cada VM). Todo lo demás se bloquea. |
| pfSense, LAN | Las VM salen a internet, pero no pueden llegar a redes privadas (RFC 1918) ni a la red local del anfitrión. Solo se permite el DNS hacia pfSense. |
| Web | HTTPS con certificado autofirmado en el chat y en LAM. |
| LDAP | Login con *bind* del propio usuario y comprobación de grupo. Se rechaza la contraseña vacía, que LDAP aceptaría como acceso anónimo, y se escapan los valores de los filtros. |
| PostgreSQL | El MCP usa el usuario `lector`: solo `SELECT`, sesiones de solo lectura y un máximo de 10 segundos por consulta. La base de datos solo escucha en `localhost`, y la contraseña está en `~/.pgpass`, fuera del código. |
| MCP | No se puede acceder desde fuera de `LAB-LAN`, porque pfSense no redirige ningún puerto hacia el 8000. |

## Resultados

Pruebas a mano con Qwen3 4B:

| Pregunta | Herramienta | Resultado |
|---|---|---|
| ¿Cuáles son los cinco estados con más porcentaje de pedidos entregados con retraso? | `retrasos_por_estado` | ✅ AL 23,9 %, MA 19,7 %, PI 16,0 %, CE 15,3 %, SE 15,2 % |
| ¿Cuántos días tarda de media un pedido a SP en 2018 y qué porcentaje llega tarde? | `resumen_entregas` | ✅ 8,3 días y 6,8 % |
| ¿Qué tres categorías de producto tienen el envío más caro? | `coste_envio_medio` | ✅ Cifras correctas. ⚠️ Usa `$`, pero los importes están en reales (R$) |
| ¿Cómo está el pedido e481f51c…? ¿Llegó a tiempo? | `estado_pedido` | ⚠️ Datos correctos, pero dice que "no llegó a tiempo" con `llego_tarde: false`: llegó 8 días antes |
| Dime todas las tablas de la base de datos | Ninguna | ✅ Reconoce que no tiene una herramienta para eso, sin inventarse la respuesta |

Otros fallos observados:

- Con la sigla `AL` acertó la cifra, pero dijo que era **Amazonas**, cuando es **Alagoas**: las herramientas solo devuelven las siglas, y el modelo se inventa su significado.
- Al pedirle la lista de estados, explicó al usuario cómo usar la herramienta en lugar de usarla él.

**Conclusión:** cuando los datos vienen de una herramienta, las cifras son correctas. Los fallos aparecen al **interpretar** datos poco explícitos, como siglas, valores booleanos o monedas. La mejora más eficaz no es cambiar de modelo, sino que las herramientas devuelvan datos ya interpretados: nombres completos, "a tiempo" o "con retraso", y la moneda.

## Limitaciones y próximos pasos

- **SQL libre para preguntas no previstas:** añadir `describir_esquema` y `consultar_sql`, ejecutadas con el mismo usuario `lector`.
- **Evaluación sistemática:** 20-30 preguntas con respuesta conocida, para comparar herramientas concretas frente a SQL libre, y Qwen3 4B frente a un modelo mayor.
- **Respuestas más claras en las herramientas:** nombres completos de los estados, texto en lugar de valores booleanos, y la moneda.
- **Firewall en la VM `mcp`** (`ufw`), para que el puerto 8000 solo acepte conexiones de la VM `llm`.
- **LDAPS** entre el chat y OpenLDAP, y desactivar la lectura anónima del directorio.
- **Usuario de servicio sin privilegios** para el chat y el MCP, en lugar del usuario administrador.
- **IP fija** para la WAN de pfSense.
- El chat atiende **una pregunta a la vez**, porque todos los usuarios comparten el mismo modelo. Y la respuesta no aparece palabra a palabra, porque hay que leerla entera para detectar las llamadas a herramientas.

## Estructura del repositorio

```
├── chat/                  VM llm
│   ├── app.py             Web en Streamlit: login LDAP, modelo y cliente MCP
│   ├── chat-llm.service   Servicio de systemd
│   └── requirements.txt
├── mcp/                   VM mcp
│   ├── servidor.py        Servidor MCP con las cuatro herramientas
│   ├── probar.py          Cliente de prueba, sin modelo
│   ├── mcp-olist.service  Servicio de systemd
│   └── requirements.txt
├── datos/
│   ├── cargar_olist.py    Carga los CSV de Olist en PostgreSQL
│   ├── esquema.sql        Base de datos, claves, tabla zip_codes y usuario lector
│   └── requirements.txt
└── docs/                  Capturas y diagrama de la base de datos
```

## Puesta en marcha

Resumen de los pasos. Cada VM es un Ubuntu Server con IP fija en `LAB-LAN`.

1. **Hyper-V y pfSense.** Crea un switch privado `LAB-LAN`. La VM de pfSense lleva la WAN en el *Default Switch* y la LAN en `LAB-LAN` (`192.168.10.1/24`, con DHCP de `.100` a `.199`). Añade las reglas de la sección de seguridad y las redirecciones de puertos.
2. **VM `ldap`.** Instala `slapd` y `ldap-utils` con el dominio `lab.internal`, y LDAP Account Manager con HTTPS. Crea las OU `users` y `groups`, los grupos `usuarios` y `acceso-llm`, y los usuarios.
3. **VM `mcp`.**
   - Instala PostgreSQL y ejecuta la parte 1 de `datos/esquema.sql`.
   - Descarga los CSV de [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) en `~/datos-olist` y ejecuta `datos/cargar_olist.py`.
   - Ejecuta las partes 2 y 3 de `datos/esquema.sql`.
   - Guarda la contraseña de `lector` en `~/.pgpass`, con permisos `600`.
   - Crea un entorno virtual con `mcp/requirements.txt` y activa `mcp/mcp-olist.service`.
4. **VM `llm`.**
   - Crea un entorno virtual con `chat/requirements.txt`.
   - Descarga `Qwen3-4B-Q4_K_M.gguf` de [Qwen/Qwen3-4B-GGUF](https://huggingface.co/Qwen/Qwen3-4B-GGUF) en `~/modelos`.
   - Genera el certificado:
     ```bash
     openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
       -keyout certs/key.pem -out certs/cert.pem -subj "/CN=llm.lab.internal"
     ```
   - Activa `chat/chat-llm.service`.

Las rutas de los servicios y de `app.py` apuntan a `/home/rodrigo`: cámbialas por las de tu usuario.

## Datos y licencia

- **Datos:** [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), con licencia CC BY-NC-SA 4.0. No se incluyen en el repositorio: hay que descargarlos de Kaggle.
- **Modelo:** [Qwen3 4B](https://huggingface.co/Qwen/Qwen3-4B-GGUF), de Qwen.
- **Código:** licencia MIT. Ver [LICENSE](LICENSE).
