#!/usr/bin/env python3
"""Test script for custom prompt endpoints."""

import sys, os
sys.path.insert(0, os.getcwd())
from fastapi.testclient import TestClient
from app.api import app

client = TestClient(app)

def test_custom_prompt_endpoints():
    # Test 1: Upload with custom prompt
    test_pdf = "tests/fixtures/sample.pdf"
    if os.path.exists(test_pdf):
        with open(test_pdf, "rb") as f:
            files = {"file": ("sample.pdf", f, "application/pdf")}
            response = client.post("/api/ingest/upload?user_prompt=Generate 3 multiple choice questions about cloud computing.", files=files)
            print(f"Upload with prompt: {response.status_code}")
            if response.status_code == 202:
                job_data = response.json()
                job_id = job_data['job_id']
                print(f"Job ID: {job_id}")

                # Test 2: Check status
                status_response = client.get(f"/api/ingest/status/{job_id}")
                print(f"Status check: {status_response.status_code} - {status_response.json()}")

                # Test 3: Preview prompt
                preview_data = {"prompt": "Generate questions about AWS services."}
                preview_response = client.post(f"/api/ingest/{job_id}/prompt/preview", json=preview_data)
                print(f"Preview: {preview_response.status_code}")
                if preview_response.status_code == 200:
                    preview = preview_response.json()
                    print(f"Preview questions: {len(preview.get('preview_questions', []))}")

            else:
                print(f"Upload failed: {response.text[:500]}")
    else:
        print("Test PDF not found, skipping upload test")

if __name__ == "__main__":
    test_custom_prompt_endpoints()