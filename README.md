# Asynchronous Multi-Region L4 GPU Inference Pipeline

A production-grade, highly available asynchronous AI model inference pipeline. The architecture utilizes Google Cloud Run Worker Pools to host an NVIDIA L4 GPU-accelerated PyTorch container that consumes calculation tasks from a decoupled Google Cloud Pub/Sub queue using the **Competing Consumers Pattern**.

## Architecture Overview

The design separates ingestion from heavy execution. This decouples user-facing web layers from long-running GPU operations, allowing heavy parallel calculations to fail or scale smoothly without interrupting user traffic.
┌───────────────────────────────┐
              │   Inference Request Publisher │
              └───────────────┬───────────────┘
                              │ (HTTP POST)
                              ▼
              ┌───────────────────────────────┐
              │  Cloud Pub/Sub Topic/Sub Queue│
              └───────────────┬───────────────┘
                              │
     ┌────────────────────────┴────────────────────────┐
     │ (Long Polling Pull)                             │ (Long Polling Pull)
     ▼                                                 ▼
┌───────────────────────────────┐                 ┌───────────────────────────────┐
│     Cloud Run Worker Pool     │                 │     Cloud Run Worker Pool     │
│       [Region A: Europe]      │                 │        [Region B: US]         │
│  ┌─────────────────────────┐  │                 │  ┌─────────────────────────┐  │
│  │     NVIDIA L4 GPU       │  │                 │  │     NVIDIA L4 GPU       │  │
│  └─────────────────────────┘  │                 │  └─────────────────────────┘  │
└───────────────────────────────┘                 └───────────────────────────────┘
### Core Pipeline Components

1. **Google Cloud Pub/Sub (`inference-requests` Topic & Sub)**: Serves as the distributed message broker database. It securely holds incoming inference matrices. Messages are never dropped until a worker pool confirms execution.
2. **Cloud Run Worker Pools (`gpu-queue-worker`)**: High-performance "headless" (no inbound open HTTP ports) serverless workers. They use a strict outbound loop to stream, pull, and parse queue tasks.
3. **NVIDIA L4 Hardware Layer (`nvidia-l4`)**: Attaches an advanced 24GB VRAM hardware accelerator straight into the container workspace, letting PyTorch offload matrix tensor algorithms directly to CUDA cores.
4. **Self-Healing Python Runtime (`src/main.py`)**: An infinite event consumer loop optimized with safety guardrails. It pulls messages via OAuth2 tokens, inspects schema, and isolates malformed vectors so the queue never chokes.

---

## Repository File Layout

```text
cloud-run-worker-pool-inference-pubsub/
├── .gitignore               # Excludes python and system cache files from git history
├── README.md                # Comprehensive system architecture manual (this file)
├── requirements.txt         # System-wide explicit third-party module declarations
├── config.yaml              # Declarative GCP Infrastructure-as-Code blueprint
└── src/
    └── main.py              # Main infrastructure orchestration and GPU consumer loop
The Pub/Sub Queue Payload Format
The worker engine expects JSON payloads to follow a specific matrix format. If a message arrives without the key metadata structure, the worker logs it, permanently drops it from the queue, and cleanly proceeds.

Valid Test Message Blueprint
JSON
{
  "input_vector": [0.5, -1.2, 2.8, 3.1, -0.9, 0.0, 1.4, -2.5, 4.2, 1.1]
}
Deployment and End-to-End Testing
1. Deploy the Worker Pool Infrastructure
Run this command in your Cloud Shell terminal to apply your declaration blueprint to Google Cloud:

Bash
gcloud run worker-pools replace config.yaml
2. Stream Live Container Execution Logs
Open a secondary terminal or your Google Cloud Browser Console Logs tab to view the live execution logs:

Bash
gcloud logging read "resource.type=cloud_run_worker_pool AND resource.labels.worker_pool_name=gpu-queue-worker" --limit=20 --stream
3. Publish a Mock Payload to Trigger GPU Inference
While watching your logs, publish this valid multidimensional tensor payload into your queue:

Bash
gcloud pubsub topics publish inference-requests \
    --message='{"input_vector": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]}'
Your worker logs will instantly stream the following active hardware calculations:

Plaintext
L4 GPU ONLINE: NVIDIA L4 ready for inference tasks.
⚡ INFERENCE SUCCESS! Output scalar value: 1.2709348201
Queue empty... listening for tasks
4. Test Queue Guardrails Against Malformed Payloads
To verify the engine's built-in error containment, publish an invalid structural payload that lacks the input_vector marker:

Bash
gcloud pubsub topics publish inference-requests \
    --message='{"task": "malformed_test_payload", "data": "empty"}'
The script will catch it instantly, send a direct deletion response back to the Pub/Sub broker API, and prevent infinite loop processing spikes:

Plaintext
Skipping and dropping malformed payload missing 'input_vector'...
Queue empty... listening for tasks
