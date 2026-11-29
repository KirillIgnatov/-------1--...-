"""Encode calculator workouts as Garmin FIT files."""

import io
import re
import time
import zipfile

from fit_tool.fit_file import FitFile
from fit_tool.fit_file_builder import FitFileBuilder
from fit_tool.profile.messages.file_id_message import FileIdMessage
from fit_tool.profile.messages.workout_message import WorkoutMessage
from fit_tool.profile.messages.workout_step_message import WorkoutStepMessage
from fit_tool.profile.profile_type import (
    FileType,
    Intensity,
    Manufacturer,
    Sport,
    WorkoutStepDuration,
    WorkoutStepTarget,
)
from fit_tool.validation import ConformanceLevel, validate_fit_file

INTENSITY = {
    "warmup": Intensity.WARMUP,
    "interval": Intensity.INTERVAL,
    "rest": Intensity.REST,
    "cooldown": Intensity.COOLDOWN,
    "active": Intensity.ACTIVE,
}

FILE_NAME = re.compile(r"[a-z0-9-]+\.fit$")
BASE_SERIAL = 0x12345678


def _speed(seconds_per_km):
    seconds = float(seconds_per_km)
    if seconds <= 0:
        raise ValueError("Темп должен быть больше нуля.")
    return 1000.0 / seconds


def _step_message(index, step):
    message = WorkoutStepMessage()
    message.message_index = index
    message.workout_step_name = str(step["name"])
    try:
        message.intensity = INTENSITY[step["intensity"]]
    except KeyError as exc:
        raise ValueError("Неизвестная интенсивность шага.") from exc

    duration = step.get("duration")
    if duration == "time":
        message.duration_type = WorkoutStepDuration.TIME
        message.duration_time = float(step["seconds"])
        message.target_type = WorkoutStepTarget.OPEN
        message.target_value = 0
        return message

    if duration != "distance":
        raise ValueError("Неизвестный тип шага.")
    if "paceSlow" not in step or "paceFast" not in step:
        raise ValueError("У шага «" + str(step.get("name", "")) + "» нет темпа.")

    message.duration_type = WorkoutStepDuration.DISTANCE
    message.duration_distance = float(step["meters"])
    message.target_type = WorkoutStepTarget.SPEED
    message.target_value = 0
    slow = _speed(step["paceSlow"])
    fast = _speed(step["paceFast"])
    message.custom_target_speed_low = min(slow, fast)
    message.custom_target_speed_high = max(slow, fast)
    return message


def encode_workout(workout, created_ms, serial_number):
    steps = workout.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError("В тренировке нет шагов.")

    builder = FitFileBuilder(strict=True, auto_define=True, min_string_size=50)
    file_id = FileIdMessage()
    file_id.type = FileType.WORKOUT
    file_id.manufacturer = Manufacturer.DEVELOPMENT.value
    file_id.product = 0
    file_id.serial_number = serial_number
    file_id.time_created = int(created_ms)
    builder.add(file_id)

    header = WorkoutMessage()
    header.workout_name = str(workout.get("name") or "Тренировка")
    header.sport = Sport.RUNNING
    header.num_valid_steps = len(steps)
    builder.add(header)

    for index, step in enumerate(steps):
        builder.add(_step_message(index, step))

    blob = builder.build_bytes()
    report = validate_fit_file(
        FitFile.from_bytes(blob),
        levels={ConformanceLevel.FILE_TYPE},
    )
    if report.has_errors:
        raise ValueError("; ".join(finding.message for finding in report.errors))
    return blob


def workouts_to_zip(payload):
    workouts = payload.get("workouts") if isinstance(payload, dict) else None
    if not isinstance(workouts, list) or not workouts:
        raise ValueError("В неделе нет тренировок.")

    created_ms = int(time.time() * 1000)
    used = set()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, workout in enumerate(workouts):
            if not isinstance(workout, dict):
                raise ValueError("Тренировка передана не объектом.")
            filename = workout.get("file")
            if not isinstance(filename, str) or FILE_NAME.fullmatch(filename) is None:
                raise ValueError("Некорректное имя файла.")
            if filename in used:
                raise ValueError("Повторяющееся имя файла.")
            used.add(filename)
            archive.writestr(
                filename,
                encode_workout(workout, created_ms + index * 1000, BASE_SERIAL + index),
            )
    return buffer.getvalue()
