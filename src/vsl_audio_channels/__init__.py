"""vsl_audio_channels: audio channel discovery, testing, selection and routing.

A standalone, independently installable Python component that lets an
application (the future host is VSL, a real-time Bible scripture detection
tool) capture a multichannel audio interface, inspect/test each input
channel independently, let an operator identify the lead speaker's
microphone, select exactly one channel, and receive that channel only as
mono PCM16 16 kHz streaming audio ready for a speech-recognition pipeline.

Quick start::

    from vsl_audio_channels import AudioChannelService

    service = AudioChannelService()
    for dev in service.list_input_devices():
        print(dev.index, dev.name, dev.max_input_channels)

    service.open(device_index)
    service.start_channel_test(0)          # test Channel 1
    service.start_monitoring()             # listen on headphones
    service.stop_channel_test()
    consumer = service.add_audio_consumer()
    service.select_channel(0)              # lead-speaker channel
    for packet in iter(lambda: consumer.get_packet(timeout=1), None):
        ...  # packet.samples: int16 mono @ 16 kHz

See README.md for the full integration guide, hardware limitations
(mixed-down mixers cannot be separated in software) and threading model.
"""

__version__ = "1.0.0"
from .exceptions import (
    AudioChannelError,
    AudioDeviceError,
    CaptureError,
    ChannelSelectionError,
    ChannelTestError,
    ConfigurationError,
    ConversionError,
    DeviceNotFoundError,
    DeviceUnavailableError,
    InvalidChannelSelectionError,
    MonitoringError,
    NoInputDeviceError,
    ServiceStateError,
    UnsupportedCaptureFormatError,
    UnsupportedChannelCountError,
    UnsupportedResamplingError,
    UnsupportedSampleRateError,
)
from .configuration import ChannelRouterConfig
from .models import (
    AudioBlock,
    AudioPacket,
    ChannelInfo,
    ChannelMetrics,
    DeviceInfo,
    RoutedChunk,
    SelectionEvent,
    TestState,
)
from .devices import DeviceRegistry
from .capture import MultichannelCapture
from .channel_analyzer import ChannelAnalyzer
from .channel_router import ChannelRouter
from .channel_monitor import IsolatedChannelMonitor
from .audio_converter import StreamingAudioConverter, StreamingResampler
from .service import AudioChannelService, AudioConsumer, SessionInfo, ServiceState

__all__ = [
    "__version__",
    # public API
    "AudioChannelService",
    "AudioConsumer",
    "SessionInfo",
    "ServiceState",
    "ChannelRouterConfig",
    "DeviceInfo",
    "ChannelInfo",
    "ChannelMetrics",
    "AudioPacket",
    "AudioBlock",
    "SelectionEvent",
    "TestState",
    # building blocks (advanced use)
    "DeviceRegistry",
    "MultichannelCapture",
    "ChannelAnalyzer",
    "ChannelRouter",
    "IsolatedChannelMonitor",
    "StreamingAudioConverter",
    "StreamingResampler",
    "RoutedChunk",
    # errors
    "AudioChannelError",
    "AudioDeviceError",
    "CaptureError",
    "ChannelSelectionError",
    "ChannelTestError",
    "ConfigurationError",
    "ConversionError",
    "DeviceNotFoundError",
    "DeviceUnavailableError",
    "InvalidChannelSelectionError",
    "MonitoringError",
    "NoInputDeviceError",
    "ServiceStateError",
    "UnsupportedCaptureFormatError",
    "UnsupportedChannelCountError",
    "UnsupportedResamplingError",
    "UnsupportedSampleRateError",
]
