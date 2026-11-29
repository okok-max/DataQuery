"""Serve the 4-bit DataQuery intent adapter on the local machine."""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
from threading import Lock
import time
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError

from my_intent_eval import (
    MAX_INTENT_OUTPUT_TOKENS, ROOT, IntentAnalysis, generate_intent_output,
    load_intent_model, parse_intent_output, tokenize_intent_prompt,
)


MODEL_ID = 'querymind-intent-v2'
INTENT_SCHEMA = IntentAnalysis.model_json_schema()
MAX_REQUEST_BYTES = 1024 * 1024
logger = logging.getLogger(__name__)


class ChatMessage(BaseModel):
    role: Literal['system', 'user', 'assistant']
    content: str


class NamedSchema(BaseModel):
    name: str
    definition: dict = Field(alias='schema')


class SchemaResponseFormat(BaseModel):
    type: Literal['json_schema']
    json_schema: NamedSchema


class ChatRequest(BaseModel):
    model: str
    messages: list[ChatMessage] = Field(min_length=1)
    response_format: SchemaResponseFormat | None = None
    max_tokens: int = Field(default=MAX_INTENT_OUTPUT_TOKENS, ge=1, le=MAX_INTENT_OUTPUT_TOKENS)
    temperature: float = Field(default=0, ge=0, le=0)
    stream: Literal[False] = False


class IntentRequestHandler(BaseHTTPRequestHandler):
    server: IntentServer
    timeout = 15

    def send_json(self, status: HTTPStatus, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            logger.debug('The client disconnected before reading the intent result.')

    def send_error_json(self, status: HTTPStatus, message: str) -> None:
        kind = 'server_error' if status >= 500 else 'invalid_request_error'
        self.send_json(status, {'error': {'message': message, 'type': kind}})

    def do_GET(self) -> None:
        if self.path != '/v1/models':
            self.send_error_json(HTTPStatus.NOT_FOUND, 'Unknown endpoint.')
            return
        self.send_json(HTTPStatus.OK, {
            'object': 'list',
            'data': [{'id': MODEL_ID, 'object': 'model', 'created': self.server.started_at, 'owned_by': 'local'}],
        })

    def do_POST(self) -> None:
        if self.path != '/v1/chat/completions':
            self.send_error_json(HTTPStatus.NOT_FOUND, 'Unknown endpoint.')
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_REQUEST_BYTES:
                raise ValueError('Invalid request size')
            request = ChatRequest.model_validate_json(self.rfile.read(size), strict=True)
        except ValueError:
            self.send_error_json(HTTPStatus.BAD_REQUEST, 'Expected a valid, non-streaming intent chat request.')
            return
        if request.model != MODEL_ID:
            self.send_error_json(HTTPStatus.NOT_FOUND, f'Use model {MODEL_ID}.')
            return
        if request.response_format is not None and request.response_format.json_schema.definition != INTENT_SCHEMA:
            self.send_error_json(HTTPStatus.BAD_REQUEST, 'The service accepts the DataQuery IntentAnalysis schema.')
            return

        if not self.server.inference_lock.acquire(blocking=False):
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, 'The intent model is busy.')
            return
        try:
            messages = [message.model_dump() for message in request.messages]
            inputs = tokenize_intent_prompt(self.server.model, self.server.tokenizer, messages)
            raw, prompt_tokens, completion_tokens = generate_intent_output(
                self.server.model, self.server.tokenizer, self.server.generation, inputs,
                max_tokens=request.max_tokens,
            )
        except (RuntimeError, ValueError) as exc:
            logger.warning('Intent generation failed (%s).', type(exc).__name__)
            self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, 'Intent generation failed.')
            return
        finally:
            self.server.inference_lock.release()

        try:
            analysis = parse_intent_output(raw, strict=True)
        except ValueError as exc:
            error_types = [issue['type'] for issue in exc.errors(include_input=False)] if isinstance(exc, ValidationError) else []
            logger.warning('Generated intent failed validation (%s).', ', '.join(error_types) or 'missing fields')
            self.send_error_json(HTTPStatus.BAD_GATEWAY, 'Model output did not match IntentAnalysis.')
            return

        self.send_json(HTTPStatus.OK, {
            'id': f'chatcmpl-{uuid4().hex}',
            'object': 'chat.completion',
            'created': int(time.time()),
            'model': MODEL_ID,
            'choices': [{
                'index': 0,
                'message': {'role': 'assistant', 'content': analysis.model_dump_json()},
                'finish_reason': 'length' if completion_tokens >= request.max_tokens else 'stop',
            }],
            'usage': {
                'prompt_tokens': prompt_tokens, 'completion_tokens': completion_tokens,
                'total_tokens': prompt_tokens + completion_tokens,
            },
        })


class IntentServer(ThreadingHTTPServer):
    def __init__(self, port: int, model: Any, tokenizer: Any, generation: Any):
        self.model = model
        self.tokenizer = tokenizer
        self.generation = generation
        self.inference_lock = Lock()
        self.started_at = int(time.time())
        super().__init__(('127.0.0.1', port), IntentRequestHandler)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, default=ROOT / 'models/Qwen3-4B-Instruct-2507')
    parser.add_argument('--adapter', type=Path, default=ROOT / 'models/intent-adapter-qwen3-4b-v2')
    parser.add_argument('--port', type=int, default=8001)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('--port must be between 1 and 65535')

    logging.basicConfig(level=logging.INFO)
    try:
        model, tokenizer, generation = load_intent_model(args.model, args.adapter, load_in_4bit=True)
        with IntentServer(args.port, model, tokenizer, generation) as server:
            logger.info('%s listening at http://127.0.0.1:%d/v1', MODEL_ID, args.port)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
