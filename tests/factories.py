from beets.library import Item
from datetime import datetime
from datetime import timezone
import factory


class TrackFactory(factory.Factory):
    class Meta:
        model = Item

    title = factory.Sequence(lambda n: f"Track {n}")
    artist = factory.LazyAttribute(lambda obj: obj.albumartist)
    album = factory.Faker("sentence", nb_words=3)
    albumartist = factory.Faker("name")
    track = 1


def create_album(*, num_tracks=1, **attrs):
    album = attrs.pop("album", False) or factory.Faker("sentence", nb_words=3)
    albumartist = attrs.pop("albumartist", False) or factory.Faker("name")
    return [
        TrackFactory(
            track=number,
            album=album,
            albumartist=albumartist,
            artist=albumartist,
            **attrs,
        )
        for number in range(1, num_tracks + 1)
    ]
