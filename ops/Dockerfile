FROM postgres:17
RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*
COPY maintenance.py /maintenance.py
ENTRYPOINT ["python3", "/maintenance.py"]
CMD ["daily"]
