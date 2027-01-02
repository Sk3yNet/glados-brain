# syntax=docker/dockerfile:1
# GLaDOS vision: face tracking + recognition. Built from the repo root:
#   docker build -f vision/Dockerfile .
FROM python:3.12-slim
WORKDIR /app
COPY vision/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# OpenCV Zoo models (Apache 2.0): YuNet finds faces, SFace recognizes them.
ADD --checksum=sha256:8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 \
    https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx /models/
ADD --checksum=sha256:0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79 \
    https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx /models/
# YOLOX-S spots the cat.
ADD --checksum=sha256:c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063 \
    https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx /models/
# Shares the brain's Home Assistant client.
COPY brain/__init__.py brain/ha.py ./brain/
COPY vision ./vision
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "vision"]
