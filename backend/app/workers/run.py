"""Worker de ingesta e indexación (se implementa el Día 1).

Por ahora solo se mantiene vivo para que `docker compose --profile app up` no falle.
"""

import time

if __name__ == "__main__":
    print("worker AIMA: esperando implementación de la cola (Día 1)", flush=True)
    while True:
        time.sleep(60)
