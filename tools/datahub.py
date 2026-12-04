#!/usr/bin/env python3
"""Read the FACET release on the datahub: listings, episode tables, Parquet rows and single video frames.

The release lives under ``public/meta/annotation/release/<dataset>/<product>/`` of the ``manip``
bucket, next to the source datasets it annotates (``public/real/`` and ``public/sim/``). Its
products are stored in two ways, and the homepage shows both:

* video streams under ``videos/``, one shard per shard of the source RGB video and frame-aligned
  with it: depth (12-bit gray), surface normals, edges and optical flow;
* Parquet records under ``data/`` with one row per video frame, ``observation.<product>.<camera>``:
  instance tracks, end-effector traces, the DINOv2 and CLIP token codes, the camera pose; and
  under ``meta/``, the subtask intervals of each episode.

Frame numbers are those of the source dataset: ``frame_index`` counts the frames of an episode's
RGB video, and the source's episode table (``meta/episodes``) says in which shard and at which time
each episode starts.

Credentials come from the environment (``AWS_ENDPOINT_URL``, ``AWS_ACCESS_KEY_ID``,
``AWS_SECRET_ACCESS_KEY``) or, failing that, from the ``datahub`` remote of the user's rclone
configuration. They are only ever held in memory.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import subprocess
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3
import botocore
import numpy as np
import pyarrow.parquet as pq

LOGGER = logging.getLogger("datahub")

BUCKET = "manip"
RELEASE = "public/meta/annotation/release"
RCLONE_REMOTE = "datahub"
FRAME_TIMEOUT = 120                                   # seconds one FFmpeg frame extraction may take
LISTING_RETRIES = 8
FILE_NUMBER = re.compile(r"file-(\d+)\.(mp4|parquet)$")

# the video folders of the products that are stored as video streams: product -> folder name pattern
VIDEO_FOLDERS = {
    "depth": "observation.depth.{camera}",
    "normal": "observation.images.{camera}",
    "edge": "observation.images.{camera}",
    "optical_flow": "observation.optical_flow.{camera}",
}
PIXEL_FORMATS = {"depth": "gray16le"}                 # the others decode to RGB


@dataclass(frozen=True)
class Dataset:
    """A released dataset: where its release and its source live, and the camera the tiles show.

    Attributes:
        name: The dataset's folder in the release.
        kind: ``real`` or ``sim``.
        fps: The frame rate of its videos.
        camera: The third-person camera the tiles show.
        size: That camera's frame size in pixels, as (width, height).
        source: The root of the source dataset.
        per_episode_files: Whether the release keeps one shard per episode (AgiBotWorld) instead
            of about a hundred episodes per shard.
    """

    name: str
    kind: str
    fps: float
    camera: str
    size: tuple[int, int]
    source: str
    per_episode_files: bool

    def parts(self, split: str, task: str, schema: str = "") -> str:
        """Return the path parts that all of the dataset's folders share, from the split down."""
        return "/".join(part for part in (split, task, schema) if part)

    def release_root(self, product: str, split: str, task: str, schema: str = "") -> str:
        """Return the prefix of a product's folder for one task."""
        return "/".join((RELEASE, self.name, product, self.parts(split, task, schema))) + "/"

    def source_root(self, split: str, task: str, schema: str = "") -> str:
        """Return the prefix of the source dataset's folder for one task."""
        return "/".join((self.source.rstrip("/"), self.parts(split, task, schema))) + "/"

    def source_video(self, split: str, task: str, schema: str, shard: int) -> str:
        """Return the key of the source RGB video shard `shard` of a task."""
        return self.source_root(split, task, schema) + f"videos/observation.images.{self.camera}/chunk-000/file-{shard:03d}.mp4"

    def product_video(self, product: str, split: str, task: str, schema: str, shard: int) -> str:
        """Return the key of the release's video shard `shard` of a product for a task.

        Raises:
            ValueError: If the product is not stored as a video stream.
        """
        if product not in VIDEO_FOLDERS:
            raise ValueError(f"{product} is not stored as a video stream")
        folder = VIDEO_FOLDERS[product].format(camera=self.camera)
        return self.release_root(product, split, task, schema) + f"videos/{folder}/chunk-000/file-{shard:03d}.mp4"


DATASETS: dict[str, Dataset] = {
    "ABC-130K": Dataset("ABC-130K", "real", 30.0, "top_camera", (640, 480), "public/real/ABC-130K-v3", False),
    "AgibotWorld": Dataset("AgibotWorld", "real", 30.0, "head", (640, 480), "public/real/AgibotWorld", True),
    "robotwin": Dataset("robotwin", "sim", 15.0, "cam_high", (320, 240), "public/sim/robotwin", False),
    "abc-sim": Dataset("abc-sim", "sim", 30.0, "top", (224, 168), "public/sim/abc-sim", False),
}
# the split each dataset's tiles are sampled from (RoboTwin has two, which are both used)
SPLITS = {"ABC-130K": ("train",), "AgibotWorld": ("gripper-v3",), "robotwin": ("clean", "randomized"), "abc-sim": ("train",)}
# the datasets whose tasks live in their own folder with one camera schema below it
TASKED = {"ABC-130K", "AgibotWorld", "robotwin"}


@dataclass(frozen=True)
class Episode:
    """One episode as the source dataset describes it.

    Attributes:
        index: The episode's number in its task.
        frames: Its length in frames.
        instruction: Its task text.
        shard: The number of the RGB video shard that holds it.
        start: When it starts in that shard, in seconds.
    """

    index: int
    frames: int
    instruction: str
    shard: int
    start: float

    def video_frame(self, frame: int, fps: float) -> int:
        """Return the number of frame `frame` of the episode inside its RGB video shard."""
        return round(self.start * fps) + frame


@dataclass(frozen=True)
class RowLocation:
    """Where one release row lies: the Parquet shard, its row group and the row's offset in it."""

    key: str
    row_group: int
    offset: int


def rclone_remote(name: str) -> dict[str, str]:
    """Return the options of one remote in rclone's configuration, or an empty dictionary if there is none."""
    result = subprocess.run(["rclone", "config", "dump"], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return {}
    try:
        remotes = json.loads(result.stdout)
    except ValueError:
        return {}
    remote = remotes.get(name)
    return remote if isinstance(remote, dict) else {}


def credentials() -> tuple[str, str, str]:
    """Return the datahub's endpoint, access key and secret key.

    Raises:
        RuntimeError: If neither the environment nor rclone's configuration holds all three.
    """
    values = [os.environ.get(name) for name in ("AWS_ENDPOINT_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")]
    if not all(values):                        # rclone spells the keys either way
        remote = rclone_remote(RCLONE_REMOTE)
        values = [remote.get("endpoint"), remote.get("access_key_id") or remote.get("access_key"),
                  remote.get("secret_access_key") or remote.get("secret_key")]
    if not all(values):
        raise RuntimeError(
            "the datahub's credentials are not set: export AWS_ENDPOINT_URL, AWS_ACCESS_KEY_ID and "
            f"AWS_SECRET_ACCESS_KEY, or configure an rclone remote named {RCLONE_REMOTE!r}")
    return values[0], values[1], values[2]


def make_client() -> botocore.client.BaseClient:
    """Return a client for the datahub.

    The checksum options are turned off because Ceph answers a ranged GET with the checksum of the
    whole object, which does not match the range.
    """
    endpoint, access, secret = credentials()
    config = botocore.config.Config(
        signature_version="s3v4", connect_timeout=10, read_timeout=60, retries={"max_attempts": 6, "mode": "standard"},
        request_checksum_calculation="when_required", response_checksum_validation="when_required",
        s3={"addressing_style": "path", "max_pool_connections": 32},
    )
    return boto3.client("s3", endpoint_url=endpoint, aws_access_key_id=access, aws_secret_access_key=secret,
                        region_name="us-east-1", config=config)


def leaf_paths(parquet: pq.ParquetFile, column: str, fields: Sequence[str]) -> list[str]:
    """Return the paths of the Parquet leaf columns under `column` that hold one of the named fields.

    A field of a list of structs is stored as ``<column>.list.element.<field>``; a list field of the
    struct has ``.list.element`` of its own.

    Args:
        parquet: The shard.
        column: The root column, for example ``observation.ee_trace.head``.
        fields: The struct field names wanted.

    Returns:
        The leaf paths, in the schema's order.
    """
    paths = []
    for index in range(len(parquet.schema)):
        path = parquet.schema.column(index).path
        if not path.startswith(column + "."):
            continue
        segments = path.split(".")
        while segments and segments[-1] in ("list", "element"):
            segments.pop()
        if segments and segments[-1] in fields:
            paths.append(path)
    return paths


def _replace(temporary: Path, path: Path) -> None:
    """Move a written cache file into place, keeping whatever another process put there first."""
    try:
        temporary.replace(path)
    except FileNotFoundError:
        pass

    # ---- listings


class RemoteFile(io.RawIOBase):
    """A read-only, seekable file over one object, fetched by HTTP range on demand (for PyArrow)."""

    def __init__(self, hub: Datahub, key: str) -> None:
        super().__init__()
        self._hub = hub
        self._key = key
        self._pos = 0
        self._size = hub.size(key)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            self._pos = offset
        elif whence == 1:
            self._pos += offset
        else:
            self._pos = self._size + offset
        return self._pos

    def read(self, size: int = -1) -> bytes:
        size = self._size - self._pos if size < 0 else min(size, self._size - self._pos)
        if size <= 0:
            return b""
        data = self._hub.range(self._key, self._pos, size)
        self._pos += len(data)
        return data

    def readinto(self, buffer) -> int:  # noqa: ANN001 - PyArrow passes a writable memoryview or bytearray
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)


class Datahub:
    """The bucket as the tools read it.

    Listings, object sizes, episode tables and Parquet row indexes are cached under ``cache_dir``
    when one is given, so that a build does not list the same folders again; delete the folder to
    see changes on the datahub.
    """

    def __init__(self, cache_dir: Path | None = None) -> None:
        self._client: botocore.client.BaseClient | None = None
        self._cache_dir = cache_dir
        self._sizes: dict[str, int] = {}
        self._parquets: dict[str, pq.ParquetFile] = {}
        self._row_index: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

    # ---- storage

    def client(self) -> botocore.client.BaseClient:
        """Return the S3 client, creating it on first use."""
        if self._client is None:
            self._client = make_client()
        return self._client

    def size(self, key: str) -> int:
        """Return the size of one object in bytes."""
        if key not in self._sizes:
            self._sizes[key] = self.client().head_object(Bucket=BUCKET, Key=key)["ContentLength"]
        return self._sizes[key]

    def range(self, key: str, offset: int, size: int) -> bytes:
        """Return `size` bytes of one object from `offset`."""
        return self.client().get_object(Bucket=BUCKET, Key=key, Range=f"bytes={offset}-{offset + size - 1}")["Body"].read()

    def read(self, key: str) -> bytes:
        """Return one whole object."""
        return self.client().get_object(Bucket=BUCKET, Key=key)["Body"].read()

    def presign(self, key: str) -> str:
        """Return a URL that fetches one object for the next hour, for FFmpeg."""
        return self.client().generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=3600)

    def parquet(self, key: str) -> pq.ParquetFile:
        """Return the Parquet reader of one shard, reading over ranged requests (kept for reuse)."""
        if key not in self._parquets:
            self._parquets[key] = pq.ParquetFile(RemoteFile(self, key))
        return self._parquets[key]

    def _cached(self, group: str, name: str, load) -> list[Any]:  # noqa: ANN001
        """Return a listing's entries: from disk when a cache directory is set and holds it, else from `load`."""
        path = None
        if self._cache_dir is not None:
            digest = hashlib.md5(name.encode()).hexdigest()
            path = self._cache_dir / group / f"{digest}.json"
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        value = load()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
            temporary.write_text(json.dumps(value), encoding="utf-8")
            _replace(temporary, path)                  # another process may have written it meanwhile
        return value


    def _pages(self, prefix: str, delimiter: str) -> Iterator[dict[str, Any]]:
        """Yield the pages of one listing; Ceph drops a listing now and then, so retry with backoff."""
        token, attempts = None, 0
        while True:
            request: dict[str, Any] = {"Bucket": BUCKET, "Prefix": prefix, "MaxKeys": 1000}
            if delimiter:
                request["Delimiter"] = delimiter
            if token:
                request["ContinuationToken"] = token
            try:
                page = self.client().list_objects_v2(**request)
            except (botocore.exceptions.ClientError, botocore.exceptions.ConnectionError) as error:
                attempts += 1
                if attempts > LISTING_RETRIES:
                    raise
                LOGGER.warning("listing %s failed (%s); retry %d of %d", prefix, error.__class__.__name__, attempts, LISTING_RETRIES)
                time.sleep(min(2.0 ** attempts, 20))
                continue
            attempts = 0
            yield page
            if not page.get("IsTruncated"):
                return
            token = page["NextContinuationToken"]

    def list(self, prefix: str) -> list[tuple[str, int]]:
        """Return the (key, size) of every object under `prefix`, sorted by key."""
        def load() -> list[list]:
            return sorted([entry["Key"], entry["Size"]] for page in self._pages(prefix, "") for entry in page.get("Contents", []))

        pairs = self._cached("listings", prefix, load)
        return [(key, size) for key, size in pairs]

    def dirs(self, prefix: str) -> list[str]:
        """Return the folder prefixes directly under `prefix`, sorted."""
        def load() -> list[str]:
            return sorted(child["Prefix"] for page in self._pages(prefix, "/") for child in page.get("CommonPrefixes", []))

        return self._cached("folders", prefix, load)

    # ---- videos

    def frame(self, key: str, index: int, fps: float, size: tuple[int, int], pixel_format: str) -> np.ndarray:
        """Decode one frame of a video object.

        FFmpeg seeks over a presigned URL, so that only the frames around the wanted one are read.
        The seek target is half a frame before it: with accurate seeking, the first frame output is
        the first one at or after the target, which is the wanted one.

        Args:
            key: The video object.
            index: The frame's number in the video.
            fps: The video's frame rate.
            size: The frame size in pixels, as (width, height).
            pixel_format: The pixel format to decode to: ``rgb24`` or ``gray16le``.

        Returns:
            The frame: an array of shape (height, width, 3) of uint8, or (height, width) of
            little-endian uint16 for gray frames (a 12-bit code is stored in the upper 12 bits).

        Raises:
            RuntimeError: If FFmpeg fails, times out or returns a frame of another size.
        """
        width, height = size
        channels = {"rgb24": 3, "gray16le": 1}[pixel_format]
        command = ["ffmpeg", "-v", "error", "-threads", "1", "-rw_timeout", "30000000",
                   "-ss", f"{(index - 0.5) / fps:.6f}", "-i", self.presign(key), "-frames:v", "1",
                   "-f", "rawvideo", "-pix_fmt", pixel_format, "-"]
        try:
            result = subprocess.run(command, capture_output=True, check=False, timeout=FRAME_TIMEOUT)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"FFmpeg timed out on {key.rsplit('/', 1)[-1]}, frame {index}") from error
        expected = width * height * channels * (2 if pixel_format == "gray16le" else 1)
        if result.returncode != 0 or len(result.stdout) != expected:
            detail = result.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no frame"]
            raise RuntimeError(f"FFmpeg could not decode frame {index} of {key.rsplit('/', 1)[-1]}: {detail[0]}")
        shape = (height, width) if channels == 1 else (height, width, 3)
        return np.frombuffer(result.stdout, dtype="<u2" if pixel_format == "gray16le" else np.uint8).reshape(shape)

    # ---- the release

    def tasks(self, dataset: Dataset, split: str) -> list[str]:
        """Return the tasks of one split, as the depth product's folder names them."""
        if dataset.name not in TASKED:
            return [""]
        prefix = RELEASE + f"/{dataset.name}/depth/{split}/"
        return sorted(folder.rstrip("/").rsplit("/", 1)[-1] for folder in self.dirs(prefix))

    def schema(self, root: str) -> str:
        """Return the camera schema folder below a task's folder in the release (empty for datasets without one).

        Args:
            root: The depth product's folder of one task.

        Raises:
            LookupError: If the task has no folder of its own in the release.
        """
        names = [folder.rstrip("/").rsplit("/", 1)[-1] for folder in self.dirs(root)]
        schemas = [name for name in names if name.startswith("schema=")]
        if not schemas and names and not {"data", "videos"} & set(names):
            raise LookupError(f"no camera schema below {root}")
        return schemas[0] if schemas else ""

    def episodes(self, dataset: Dataset, split: str, task: str, schema: str = "") -> list[Episode]:
        """Return the episodes of one task as its source dataset describes them.

        Raises:
            RuntimeError: If the source holds no episode table.
        """
        root = dataset.source_root(split, task, schema)
        camera = f"videos/observation.images.{dataset.camera}/"

        def load() -> list[dict[str, Any]]:
            keys = [key for key, _ in self.list(root + "meta/episodes/") if key.endswith(".parquet")]
            if not keys:
                raise RuntimeError(f"{root} has no episode table")
            names = ["episode_index", "length", "tasks", camera + "file_index", camera + "from_timestamp"]
            rows = []
            for key in keys:
                table = pq.read_table(RemoteFile(self, key), columns=names)
                rows.extend(table.to_pylist())
            return [dict(index=row["episode_index"], frames=row["length"], instruction=(row["tasks"] or [""])[0],
                         shard=row[camera + "file_index"], start=row[camera + "from_timestamp"]) for row in rows]

        return [Episode(**row) for row in self._cached("episodes", root, load)]

    def table(self, key: str, columns: Sequence[str]) -> list[dict[str, Any]]:
        """Return the rows of a small Parquet object with the named columns, as dictionaries."""
        return pq.read_table(RemoteFile(self, key), columns=columns).to_pylist()

    def has_column(self, root: str, column: str) -> bool:
        """Return whether a product's data shards hold a column (a task's release may lack a camera's)."""
        files = self.data_files(root)
        return bool(files) and column in self.parquet(files[0][1]).schema_arrow.names

    def data_files(self, root: str) -> list[tuple[int, str]]:
        """Return a product's Parquet shards under ``data/`` as (file number, key), by file number."""
        found = []
        for key, _ in self.list(root + "data/"):
            match = FILE_NUMBER.search(key)
            if match and match.group(2) == "parquet":
                found.append((int(match.group(1)), key))
        return sorted(found)

    def _rows_of(self, key: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return the episode numbers, frame numbers and row-group starts of one Parquet shard."""
        if key in self._row_index:
            return self._row_index[key]
        path = None
        if self._cache_dir is not None:
            path = self._cache_dir / "rows" / (hashlib.md5(key.encode()).hexdigest() + ".npz")
            if path.exists():
                with np.load(path) as stored:
                    self._row_index[key] = (stored["episodes"], stored["frames"], stored["starts"])
                    return self._row_index[key]
        parquet = self.parquet(key)
        table = parquet.read(columns=["episode_index", "frame_index"])
        groups = np.cumsum([0] + [parquet.metadata.row_group(group).num_rows for group in range(parquet.metadata.num_row_groups)])
        value = (table.column("episode_index").to_numpy(), table.column("frame_index").to_numpy(), groups)
        self._row_index[key] = value
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(f"{path.stem}.{os.getpid()}.tmp.npz")
            np.savez(temporary, episodes=value[0], frames=value[1], starts=value[2])
            _replace(temporary, path)
        return value

    def released_episodes(self, dataset: Dataset, root: str, total: int) -> set[int] | None:
        """Return the episodes a product's data shards hold rows for.

        The release is still partial for some tasks. AgiBotWorld keeps one shard per episode, so
        its shard numbers are the episodes; for the others, the shards in order are checked at
        both ends, and read one by one only when they do not span every episode.

        Args:
            dataset: The dataset the product belongs to.
            root: The product folder's prefix for one task.
            total: How many episodes the task has.

        Returns:
            The episode numbers that have rows, or ``None`` if all of them do.
        """
        files = self.data_files(root)
        if dataset.per_episode_files:
            return {number for number, _ in files}
        if files and self._rows_of(files[0][1])[0][0] == 0 and self._rows_of(files[-1][1])[0][-1] == total - 1:
            return None
        return {int(episode) for _, key in files for episode in np.unique(self._rows_of(key)[0])}

    def locate(self, dataset: Dataset, root: str, episode: int, frame: int) -> RowLocation | None:
        """Find the release row of one frame of one episode in a product's data shards.

        Args:
            dataset: The dataset the product belongs to.
            root: The product folder's prefix for one task.
            episode: The episode's number.
            frame: The frame's number in the episode.

        Returns:
            Where the row lies, or ``None`` if the release has no such row.
        """
        return self._find(dataset, root, episode, lambda frames: frames == frame)

    def nearest(self, dataset: Dataset, root: str, episode: int, frame: int, reach: int) -> RowLocation | None:
        """Find the release row of the frame nearest to `frame` of an episode, for a product that
        does not have a row for every frame (CLIP's codes come at 2 Hz).

        Args:
            dataset: The dataset the product belongs to.
            root: The product folder's prefix for one task.
            episode: The episode's number.
            frame: The frame's number in the episode.
            reach: How many frames away to look.

        Returns:
            Where the nearest frame's row lies, or ``None`` if there is none.
        """
        return self._find(dataset, root, episode, lambda frames: np.abs(frames - frame) <= reach)

    def _find(self, dataset: Dataset, root: str, episode: int, matches) -> RowLocation | None:  # noqa: ANN001
        """Find the first row of an episode whose frame number `matches`, in order of frame number."""
        files = self.data_files(root)
        if dataset.per_episode_files:
            candidates = [key for number, key in files if number == episode]
        else:
            candidates = self._shard_for(files, episode)
        for key in candidates:
            episodes, frames, starts = self._rows_of(key)
            rows = np.nonzero((episodes == episode) & matches(frames))[0]
            if len(rows) == 0:
                continue
            row = int(rows[0])
            group = int(np.searchsorted(starts, row, side="right") - 1)
            return RowLocation(key, group, row - int(starts[group]))
        return None

    def _shard_for(self, files: Sequence[tuple[int, str]], episode: int) -> list[str]:
        """Return the shards that may hold an episode, by binary search over shards in episode order."""
        low, high = 0, len(files) - 1
        while low <= high:
            middle = (low + high) // 2
            episodes = self._rows_of(files[middle][1])[0]
            if episode < episodes[0]:
                high = middle - 1
            elif episode > episodes[-1]:
                low = middle + 1
            else:
                return [files[middle][1]]
        return []

    def row(self, location: RowLocation, column: str, fields: Sequence[str] = (), extra: Sequence[str] = ()) -> dict[str, Any] | None:
        """Return one release row: the named fields of the records in `column`, and the top-level `extra` columns.

        Only the columns asked for are read from the row group that holds the row.

        Args:
            location: Where the row lies.
            column: The product's column, for example ``observation.ee_trace.top_camera``.
            fields: The fields of its records to read; all of them if empty.
            extra: Top-level columns to read as well, such as ``valid_frame``.

        Returns:
            The row as a dictionary, or ``None`` if the offset is past the row group.
        """
        parquet = self.parquet(location.key)
        if column not in parquet.schema_arrow.names:
            raise LookupError(f"{location.key.rsplit('/', 1)[-1]} has no column {column}")
        names = leaf_paths(parquet, column, fields) if fields else [column]
        names += [name for name in extra if name in parquet.schema_arrow.names]
        table = parquet.read_row_group(location.row_group, columns=names)
        if location.offset >= table.num_rows:
            return None
        return table.slice(location.offset, 1).to_pylist()[0]

    def rows(self, location: RowLocation, column: str, fields: Sequence[str] = (), extra: Sequence[str] = (),
             before: int = 0, after: int = 0) -> list[dict[str, Any]]:
        """Return the rows around one release row: `before` rows above it and `after` below.

        Only the rows of the row group that holds the row are returned, so a shard with small row
        groups gives a short window.

        Args:
            location: Where the row lies.
            column: The product's column.
            fields: The fields of its records to read; all of them if empty.
            extra: Top-level columns to read as well, such as ``episode_index``.
            before: How many rows before it to read.
            after: How many rows after it to read.

        Returns:
            The rows, in order, each as a dictionary.
        """
        parquet = self.parquet(location.key)
        if column not in parquet.schema_arrow.names:
            raise LookupError(f"{location.key.rsplit('/', 1)[-1]} has no column {column}")
        names = leaf_paths(parquet, column, fields) if fields else [column]
        names += [name for name in extra if name in parquet.schema_arrow.names]
        table = parquet.read_row_group(location.row_group, columns=names)
        first = max(0, location.offset - before)
        last = min(table.num_rows, location.offset + after + 1)
        return table.slice(first, last - first).to_pylist()
