FROM apify/actor-python:3.13

# Copy requirements first so dependency installation is cached between builds
COPY requirements.txt ./

RUN pip install --no-cache-dir -r requirements.txt

# Copy the Actor source
COPY . ./

# Run the Actor with the Apify SDK for Python
CMD ["python", "-m", "src.main"]
