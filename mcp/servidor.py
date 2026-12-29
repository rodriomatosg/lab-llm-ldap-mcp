from typing import Literal
import psycopg
from psycopg.rows import dict_row
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("olist", host="0.0.0.0", port=8000)


def consultar(sql, parametros=()):
    with psycopg.connect("host=localhost dbname=olist user=lector", row_factory=dict_row) as conexion:
        return conexion.execute(sql, parametros).fetchall()


@mcp.tool()
def retrasos_por_estado(limite: int = 5) -> list[dict]:
    """Ranking de estados de Brasil por porcentaje de pedidos entregados con
    retraso (entrega real posterior a la fecha estimada). Úsala para preguntas
    sobre qué estados o regiones tienen más o menos retrasos."""
    limite = max(1, min(limite, 27))
    sql = """
        SELECT c.customer_state AS estado,
               COUNT(*) AS pedidos,
               ROUND(100.0 * AVG((o.order_delivered_customer_date
                                  > o.order_estimated_delivery_date)::int), 1)::float AS pct_retraso
        FROM orders o
        JOIN customers c USING (customer_id)
        WHERE o.order_status = 'delivered'
          AND o.order_delivered_customer_date IS NOT NULL
        GROUP BY c.customer_state
        ORDER BY pct_retraso DESC
        LIMIT %s
    """
    return consultar(sql, (limite,))


@mcp.tool()
def resumen_entregas(estado: str | None = None, anio: int | None = None) -> dict:
    """Resumen de los pedidos entregados: cuántos hay, qué porcentaje llegó con
    retraso y cuántos días tardan de media desde la compra hasta la entrega.
    Se puede filtrar por estado de Brasil (sigla de dos letras, como SP o RJ)
    y por año de compra (2016, 2017 o 2018). Sin filtros, da el total."""
    if estado:
        estado = estado.strip().upper()[:2]
    sql = """
        SELECT COUNT(*) AS pedidos_entregados,
               ROUND(100.0 * AVG((o.order_delivered_customer_date
                                  > o.order_estimated_delivery_date)::int), 1)::float AS pct_retraso,
               ROUND(AVG(EXTRACT(EPOCH FROM (o.order_delivered_customer_date
                                             - o.order_purchase_timestamp)) / 86400)::numeric, 1)::float
                     AS dias_medios_entrega
        FROM orders o
        JOIN customers c USING (customer_id)
        WHERE o.order_status = 'delivered'
          AND o.order_delivered_customer_date IS NOT NULL
          AND (%(estado)s::text IS NULL OR c.customer_state = %(estado)s)
          AND (%(anio)s::int IS NULL OR EXTRACT(YEAR FROM o.order_purchase_timestamp) = %(anio)s)
    """
    filas = consultar(sql, {"estado": estado, "anio": anio})
    return {"estado": estado or "todos", "anio": anio or "todos", **filas[0]}


@mcp.tool()
def coste_envio_medio(agrupar_por: Literal["categoria", "estado"] = "categoria",
                      limite: int = 10) -> list[dict]:
    """Coste medio del envío (flete) y precio medio de los productos, agrupado
    por categoría de producto o por estado del cliente, ordenado de más caro a
    más barato. Úsala para preguntas sobre gastos o costes de envío."""
    limite = max(1, min(limite, 50))
    grupos = {
        "categoria": ("COALESCE(t.product_category_name_english, p.product_category_name, 'sin_categoria')",
                      """JOIN products p USING (product_id)
                         LEFT JOIN product_category_name_translation t USING (product_category_name)"""),
        "estado": ("c.customer_state",
                   """JOIN orders o USING (order_id)
                      JOIN customers c USING (customer_id)"""),
    }
    columna, uniones = grupos[agrupar_por]
    sql = f"""
        SELECT {columna} AS grupo,
               COUNT(*) AS productos_vendidos,
               ROUND(AVG(i.freight_value)::numeric, 2)::float AS flete_medio,
               ROUND(AVG(i.price)::numeric, 2)::float AS precio_medio
        FROM order_items i
        {uniones}
        GROUP BY grupo
        ORDER BY flete_medio DESC
        LIMIT %s
    """
    return consultar(sql, (limite,))


@mcp.tool()
def estado_pedido(order_id: str) -> dict:
    """Información de un pedido concreto a partir de su identificador
    (order_id): estado, fecha de compra, fecha de entrega real y estimada,
    destino y si llegó con retraso."""
    sql = """
        SELECT o.order_id,
               o.order_status AS estado_pedido,
               o.order_purchase_timestamp::text AS fecha_compra,
               o.order_delivered_customer_date::text AS fecha_entrega,
               o.order_estimated_delivery_date::text AS fecha_estimada,
               c.customer_city AS ciudad,
               c.customer_state AS estado,
               CASE WHEN o.order_delivered_customer_date IS NULL THEN NULL
                    ELSE o.order_delivered_customer_date > o.order_estimated_delivery_date
               END AS llego_tarde
        FROM orders o
        JOIN customers c USING (customer_id)
        WHERE o.order_id = %s
    """
    filas = consultar(sql, (order_id.strip(),))
    return filas[0] if filas else {"error": "No existe ningún pedido con ese identificador."}


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
