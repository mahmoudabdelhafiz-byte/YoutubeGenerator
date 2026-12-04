"""Avatar video providers. Every provider takes the spoken script and returns a finished MP4."""
from .base import AvatarProvider, RenderResult  # noqa: F401


def get_provider(settings):
    name = settings.avatar_provider.lower()
    if name == "heygen":
        from .heygen import HeyGenProvider
        return HeyGenProvider(settings)
    if name == "mock":
        from .mock import MockAvatarProvider
        return MockAvatarProvider(settings)
    raise ValueError(f"unknown avatar provider: {settings.avatar_provider} (use heygen or mock)")
