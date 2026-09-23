import os
from rq import Worker, Queue
from app.pipeline.queue import get_redis_connection

listen = ["analysis_pipeline"]

def run_worker():
    conn = get_redis_connection()
    worker = Worker(listen, connection=conn)
    print(f"[RQ Worker] Started listening on queues: {listen}...")
    worker.work()

if __name__ == "__main__":
    run_worker()
