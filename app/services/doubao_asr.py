"""
Doubao ASR (Automatic Speech Recognition) Client

This module implements the client for Doubao's streaming speech recognition API.
Based on: https://www.volcengine.com/docs/6561/1354869

Protocol: WebSocket with binary frames
- Header: variable length (min 4 bytes) + payload size (4 bytes) + payload
- All integers use big-endian byte order
"""

import json
import struct
import uuid
from dataclasses import dataclass
from enum import IntEnum
from typing import AsyncIterator, Optional

import websockets
from websockets.client import WebSocketClientProtocol

from app.config import settings
from app.core.logger import logger


class MessageType(IntEnum):
    """Message types for Doubao ASR protocol"""

    FULL_CLIENT_REQUEST = 0b0001  # Full client request (with JSON)
    AUDIO_ONLY_REQUEST = 0b0010  # Audio only request
    FULL_SERVER_RESPONSE = 0b1001  # Full server response
    SERVER_ACK = 0b1011  # Server acknowledgment
    SERVER_ERROR = 0b1111  # Server error


class MessageTypeSpecific(IntEnum):
    """Message type specific flags"""

    NO_SEQUENCE = 0b0000
    POS_SEQUENCE = 0b0001
    NEG_SEQUENCE = 0b0010
    NEG_WITH_SEQUENCE = 0b0011


class MessageSerialization(IntEnum):
    """Serialization methods"""

    NO_SERIALIZATION = 0b0000
    JSON = 0b0001
    THRIFT = 0b0011
    PROTOBUF = 0b0101


class MessageCompression(IntEnum):
    """Compression methods"""

    NO_COMPRESSION = 0b0000
    GZIP = 0b0001


@dataclass
class ASRResult:
    """Speech recognition result"""

    text: str
    is_final: bool
    utterance_id: str = ""


class DoubaoASRClient:
    """
    Doubao ASR WebSocket Client

    Handles bidirectional streaming speech recognition with Doubao's API.
    """

    def __init__(
        self,
        endpoint: Optional[str] = None,
        app_key: Optional[str] = None,
        access_key: Optional[str] = None,
        resource_id: Optional[str] = None,
    ):
        self.endpoint = endpoint or settings.DOUBAO_ASR_ENDPOINT
        self.app_key = app_key or settings.DOUBAO_APP_KEY
        self.access_key = access_key or settings.DOUBAO_ACCESS_KEY
        self.resource_id = resource_id or settings.DOUBAO_RESOURCE_ID

        self._ws: Optional[WebSocketClientProtocol] = None
        self._connect_id: str = ""
        self._sequence: int = 0

    def _build_header(
        self,
        message_type: MessageType,
        message_type_specific: MessageTypeSpecific = MessageTypeSpecific.NO_SEQUENCE,
        serialization: MessageSerialization = MessageSerialization.JSON,
        compression: MessageCompression = MessageCompression.NO_COMPRESSION,
    ) -> bytes:
        """Build protocol header (4 bytes minimum)"""
        # Byte 0: Protocol version (4 bits) + Header size (4 bits)
        # Version = 1, Header size = 1 (meaning 4 bytes)
        byte0 = (0b0001 << 4) | 0b0001

        # Byte 1: Message type (4 bits) + Message type specific (4 bits)
        byte1 = (message_type << 4) | message_type_specific

        # Byte 2: Serialization (4 bits) + Compression (4 bits)
        byte2 = (serialization << 4) | compression

        # Byte 3: Reserved
        byte3 = 0b00000000

        return bytes([byte0, byte1, byte2, byte3])

    def _build_full_client_request(self, audio_config: dict) -> bytes:
        """Build full client request with audio configuration"""
        header = self._build_header(
            MessageType.FULL_CLIENT_REQUEST,
            MessageTypeSpecific.POS_SEQUENCE,
            MessageSerialization.JSON,
            MessageCompression.NO_COMPRESSION,
        )

        payload = json.dumps(audio_config, ensure_ascii=False).encode("utf-8")
        payload_size = struct.pack(">I", len(payload))

        return header + payload_size + payload

    def _build_audio_request(self, audio_data: bytes, is_last: bool = False) -> bytes:
        """Build audio only request"""
        message_type_specific = (
            MessageTypeSpecific.NEG_SEQUENCE if is_last else MessageTypeSpecific.POS_SEQUENCE
        )

        header = self._build_header(
            MessageType.AUDIO_ONLY_REQUEST,
            message_type_specific,
            MessageSerialization.NO_SERIALIZATION,
            MessageCompression.NO_COMPRESSION,
        )

        payload_size = struct.pack(">I", len(audio_data))
        return header + payload_size + audio_data

    def _parse_response(self, data: bytes) -> Optional[ASRResult]:
        """Parse server response"""
        if len(data) < 4:
            logger.warning("Response too short")
            return None

        # Parse header
        byte1 = data[1]
        message_type = (byte1 >> 4) & 0x0F

        if message_type == MessageType.SERVER_ERROR:
            # Parse error
            if len(data) > 8:
                error_code = struct.unpack(">I", data[4:8])[0]
                error_msg = data[8:].decode("utf-8", errors="ignore")
                logger.error(f"ASR Server error: code={error_code}, msg={error_msg}")
            return None

        if message_type == MessageType.SERVER_ACK:
            # Just an acknowledgment, no content
            return None

        if message_type == MessageType.FULL_SERVER_RESPONSE:
            # Parse JSON payload
            if len(data) < 8:
                return None

            payload_size = struct.unpack(">I", data[4:8])[0]
            if len(data) < 8 + payload_size:
                return None

            payload = data[8 : 8 + payload_size]

            try:
                result = json.loads(payload.decode("utf-8"))
                # Extract text from result
                # The response structure varies, common fields:
                # - result.text or result.nbest[0].sentence
                text = ""
                is_final = False
                utterance_id = result.get("utterance_id", "")

                if "result" in result:
                    res = result["result"]
                    if isinstance(res, str):
                        text = res
                    elif isinstance(res, dict):
                        text = res.get("text", "")
                        # Check for nbest results
                        if not text and "nbest" in res:
                            nbest = res["nbest"]
                            if nbest and len(nbest) > 0:
                                text = nbest[0].get("sentence", "")
                    is_final = result.get("is_final", False)
                elif "text" in result:
                    text = result["text"]
                    is_final = result.get("is_final", False)

                return ASRResult(text=text, is_final=is_final, utterance_id=utterance_id)

            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse ASR response: {e}")
                return None

        return None

    async def connect(self) -> None:
        """Establish WebSocket connection to Doubao ASR service"""
        self._connect_id = str(uuid.uuid4())
        self._sequence = 0

        headers = {
            "X-Api-App-Key": self.app_key,
            "X-Api-Access-Key": self.access_key,
            "X-Api-Resource-Id": self.resource_id,
            "X-Api-Connect-Id": self._connect_id,
        }

        # Debug: log config (mask sensitive parts)
        logger.debug(
            f"Doubao ASR config: endpoint={self.endpoint}, "
            f"app_key={self.app_key[:4]}***, "
            f"access_key={self.access_key[:4]}*** (len={len(self.access_key)}), "
            f"resource_id={self.resource_id}"
        )

        logger.info(f"Connecting to Doubao ASR: {self.endpoint}")
        try:
            self._ws = await websockets.connect(
                self.endpoint,
                additional_headers=headers,
                ping_interval=20,
                ping_timeout=10,
            )
            logger.info(f"Connected to Doubao ASR, connect_id={self._connect_id}")
        except Exception as e:
            logger.error(f"Failed to connect to Doubao ASR: {e}")
            logger.error(
                f"Headers used: app_key={self.app_key[:4]}***, resource_id={self.resource_id}"
            )
            raise

    async def start_recognition(
        self,
        sample_rate: int = 16000,
        bits: int = 16,
        channel: int = 1,
        codec: str = "pcm",
        language: str = "zh-CN",
    ) -> None:
        """
        Send initial configuration to start speech recognition.

        Args:
            sample_rate: Audio sample rate (default 16000 Hz)
            bits: Bits per sample (default 16)
            channel: Number of channels (default 1, mono)
            codec: Audio codec (pcm, wav, ogg, mp3)
            language: Recognition language
        """
        if not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")

        # Build audio configuration
        audio_config = {
            "user": {
                "uid": self._connect_id,
            },
            "audio": {
                "format": codec,
                "sample_rate": sample_rate,
                "bits": bits,
                "channel": channel,
                "codec": "raw" if codec == "pcm" else codec,
            },
            "request": {
                "model_name": "bigmodel",
                "enable_itn": True,
                "enable_punctuation": True,
                "enable_disfluency": False,
                "language": language,
            },
        }

        request = self._build_full_client_request(audio_config)
        await self._ws.send(request)
        logger.debug("Sent initial ASR configuration")

    async def send_audio(self, audio_data: bytes, is_last: bool = False) -> None:
        """
        Send audio data for recognition.

        Args:
            audio_data: Raw audio bytes
            is_last: Whether this is the last audio chunk
        """
        if not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")

        request = self._build_audio_request(audio_data, is_last)
        await self._ws.send(request)
        self._sequence += 1

    async def receive_results(self) -> AsyncIterator[ASRResult]:
        """
        Receive recognition results as an async iterator.

        Yields:
            ASRResult objects containing recognized text
        """
        if not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")

        try:
            async for message in self._ws:
                if isinstance(message, bytes):
                    result = self._parse_response(message)
                    if result and result.text:
                        yield result
                        if result.is_final:
                            break
                else:
                    logger.warning(f"Unexpected text message: {message}")
        except websockets.exceptions.ConnectionClosed as e:
            logger.info(f"ASR connection closed: {e}")

    async def close(self) -> None:
        """Close the WebSocket connection"""
        if self._ws:
            await self._ws.close()
            self._ws = None
            logger.info("Doubao ASR connection closed")


async def create_asr_session() -> DoubaoASRClient:
    """
    Create and connect a new ASR session.

    Returns:
        Connected DoubaoASRClient instance
    """
    client = DoubaoASRClient()
    await client.connect()
    await client.start_recognition()
    return client
