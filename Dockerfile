# Use official Miniconda3 image as base
FROM continuumio/miniconda3:latest

# Set working directory
WORKDIR /app

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    CONDA_AUTO_UPDATE_CONDA=false \
    CONDA_DEFAULT_CHANNELS=conda-forge

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements file
COPY requirements.txt .

# Create conda environment and install dependencies
RUN conda config --add channels conda-forge && \
    conda create -n stonker python=3.10 -y && \
    /bin/bash -c "source activate stonker && pip install --no-cache-dir -r requirements.txt"

# Copy project files
COPY . /app

# Activate conda environment and set as default
SHELL ["/bin/bash", "-c"]
RUN echo "source activate stonker" > ~/.bashrc

# Default command: start bash shell with stonker activated
ENTRYPOINT ["/bin/bash", "-c", "source activate stonker && exec bash"]
