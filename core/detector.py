import json
import random
from datetime import datetime

from models.database import Database
from models.schemas import DetectionResult
from utils.helpers import load_config
from utils.logger import get_logger

logger = get_logger("detector")


class SmokeFireDetector:
    """烟火识别检测器（模拟视频分析）

    实际部署时可接入：
    - YOLO 目标检测模型
    - 红外热成像分析
    - 烟雾颜色/纹理特征提取
    - 帧间差分运动检测
    """

    def __init__(self, config: dict):
        cfg = config.get("detection", {})
        self.confidence_threshold = cfg.get("confidence_threshold", 0.65)
        self.smoke_threshold = cfg.get("smoke_threshold", 0.60)
        self.fire_threshold = cfg.get("fire_threshold", 0.70)
        self.db = Database(config.get("system", {}).get("db_path", "./data/forest_fire.db"))
        self._frame_history: list[dict] = []

    def _analyze_frame(self, frame: dict) -> tuple[str, float, float]:
        """分析单帧图像特征"""
        smoke_conf = frame.get("smoke_confidence", 0.0)
        fire_conf = frame.get("fire_confidence", 0.0)
        features = frame.get("features", {})

        # 多特征联合判断
        smoke_score = smoke_conf
        if features.get("smoke_density", 0) > 0.5:
            smoke_score = min(1.0, smoke_score * 1.3)
        if features.get("motion_pixels_pct", 0) > 8:
            smoke_score = min(1.0, smoke_score * 1.1)

        fire_score = fire_conf
        if features.get("hot_spot_count", 0) >= 2:
            fire_score = min(1.0, fire_score * 1.4)
        if features.get("brightness_mean", 0) > 180:
            fire_score = min(1.0, fire_score * 1.2)

        if fire_score >= self.fire_threshold:
            return DetectionResult.CONFIRMED_FIRE, min(1.0, fire_score), smoke_score
        elif fire_score >= self.confidence_threshold:
            return DetectionResult.SUSPECTED_FIRE, fire_score, smoke_score
        elif smoke_score >= self.smoke_threshold:
            return DetectionResult.SUSPECTED_SMOKE, fire_score, smoke_score
        else:
            return DetectionResult.NORMAL, fire_score, smoke_score

    def detect(self, video_frames: list[dict]) -> DetectionResult:
        """对多路视频帧进行分析，输出综合检测结果"""
        result = DetectionResult()
        max_fire_conf = 0.0
        max_smoke_conf = 0.0
        worst_status = DetectionResult.NORMAL

        for frame in video_frames:
            status, fire_conf, smoke_conf = self._analyze_frame(frame)
            max_fire_conf = max(max_fire_conf, fire_conf)
            max_smoke_conf = max(max_smoke_conf, smoke_conf)

            # 取最严重的状态
            priority = {
                DetectionResult.NORMAL: 0,
                DetectionResult.SUSPECTED_SMOKE: 1,
                DetectionResult.SUSPECTED_FIRE: 2,
                DetectionResult.CONFIRMED_FIRE: 3,
            }
            if priority[status] > priority[worst_status]:
                worst_status = status

            # 记录帧分析结果
            if status != DetectionResult.NORMAL:
                logger.info(f"[烟火检测] 摄像头:{frame.get('camera_id')} {status} "
                            f"烟雾置信度:{smoke_conf:.2f} 火焰置信度:{fire_conf:.2f}")

                self.db.insert_detection_event(
                    event_type=status,
                    confidence=max(fire_conf, smoke_conf),
                    camera_id=frame.get("camera_id", "CAM-001"),
                    location=frame.get("location", ""),
                    image_features=json.dumps(frame.get("features", {}), ensure_ascii=False),
                )

        result.status = worst_status
        result.fire_confidence = max_fire_conf
        result.smoke_confidence = max_smoke_conf

        labels = {
            DetectionResult.NORMAL: "正常",
            DetectionResult.SUSPECTED_SMOKE: "疑似烟雾",
            DetectionResult.SUSPECTED_FIRE: "疑似火焰",
            DetectionResult.CONFIRMED_FIRE: "⚠ 确认火情",
        }
        result.label = labels[worst_status]
        result.timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if worst_status != DetectionResult.NORMAL:
            logger.warning(f"[烟火检测结论] {result.label} "
                           f"火焰:{max_fire_conf:.2f} 烟雾:{max_smoke_conf:.2f}")
        else:
            logger.debug(f"[烟火检测结论] 正常")

        return result
