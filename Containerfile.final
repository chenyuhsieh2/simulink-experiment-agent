# Fresh A4.3 entry point; not the historical frozen image.
FROM docker.io/library/python:3.11-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY agent.py tools.py agent_a42.py simulation_client.py agent_a43.py report_engine.py ./
COPY runner_service ./runner_service
CMD ["python", "-u", "agent_a43.py"]
