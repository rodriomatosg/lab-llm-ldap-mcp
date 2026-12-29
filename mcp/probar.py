import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    async with streamablehttp_client("http://localhost:8000/mcp") as (leer, escribir, _):
        async with ClientSession(leer, escribir) as sesion:
            await sesion.initialize()

            herramientas = await sesion.list_tools()
            for h in herramientas.tools:
                print(f"{h.name}: {h.description}\n")

            pruebas = [
                ("retrasos_por_estado", {"limite": 3}),
                ("resumen_entregas", {}),
                ("resumen_entregas", {"estado": "SP", "anio": 2018}),
                ("coste_envio_medio", {"agrupar_por": "categoria", "limite": 3}),
                ("estado_pedido", {"order_id": "e481f51cbdc54678b7cc49136f2d6af7"}),
            ]
            for nombre, argumentos in pruebas:
                print(f"=== {nombre} {argumentos}")
                resultado = await sesion.call_tool(nombre, argumentos)
                for bloque in resultado.content:
                    print(bloque.text)
                print()


asyncio.run(main())
