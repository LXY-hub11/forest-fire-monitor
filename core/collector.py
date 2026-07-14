import random
import time
import threading
from datetime import datetime, timedelta

from models.database import Database
from models.schemas import WeatherData, SoilData
from utils.helpers import random_range, wind_direction_text, load_config
from utils.logger import get_logger

logger = get_logger("collector")


class WeatherCollector:
    """气象站数据采集器（模拟）"""

    def __init__(self, config: dict):
        cfg = config.get("weather", {})
        self.station_id = cfg.get("station_id", "WS-001")
        self.location = cfg.get("location", "未知")
        self.temp_range = cfg.get("temp_range", [-10, 40])
        self.humidity_range = cfg.get("humidity_range", [10, 100])
        self.wind_speed_max = cfg.get("wind_speed_max", 40)
        self.pressure_range = cfg.get("pressure_range", [900, 1050])
        # 用于模拟连续变化
        self._last_temp = random.uniform(15, 30)
        self._last_humidity = random.uniform(30, 60)
        self._last_wind = random.uniform(0, 8)
        self._last_pressure = random.uniform(1000, 1020)
        self._last_rainfall = 0.0
        self._last_rain_date = datetime.now() - timedelta(days=random.randint(1, 20))
        self._today = datetime.now().date()

    def _evolve(self, current: float, target_range: tuple, rate: float = 0.15,
                min_val: float = -999, max_val: float = 999) -> float:
        """让值在目标范围内平滑变化"""
        target = random.uniform(*target_range)
        new_val = current + (target - current) * rate + random.uniform(-0.5, 0.5)
        return round(max(min_val, min(max_val, new_val)), 1)

    def collect(self) -> WeatherData:
        data = WeatherData()

        # 温度：季节影响 + 日变化
        month = datetime.now().month
        if month in [12, 1, 2]:        # 冬季
            base_range = (-25, 5)
        elif month in [3, 4, 5]:        # 春季
            base_range = (0, 22)
        elif month in [6, 7, 8]:        # 夏季
            base_range = (18, 38)
        else:                           # 秋季
            base_range = (5, 25)

        hour = datetime.now().hour
        daily_offset = -3 if hour < 6 else (3 if 12 <= hour <= 16 else 0)

        temp_target = (base_range[0] + daily_offset, base_range[1] + daily_offset)
        data.temperature = self._evolve(self._last_temp, temp_target,
                                        min_val=-40, max_val=55)
        self._last_temp = data.temperature

        # 湿度：与温度反相关
        humidity_adj = 60 - (data.temperature - 20) * 1.5
        data.humidity = self._evolve(self._last_humidity,
                                     (max(8, humidity_adj - 15), min(98, humidity_adj + 15)),
                                     min_val=5, max_val=100)
        self._last_humidity = data.humidity

        # 风速
        wind_target = (0.5, self.wind_speed_max * 0.7)
        data.wind_speed = self._evolve(self._last_wind, wind_target, rate=0.2,
                                       min_val=0, max_val=60)
        self._last_wind = data.wind_speed

        # 风向
        data.wind_direction = random_range(0, 360, decimals=0)

        # 气压
        data.pressure = self._evolve(self._last_pressure, self.pressure_range,
                                     min_val=850, max_val=1100)
        self._last_pressure = data.pressure

        # 降雨量（日均累计重置）
        today = datetime.now().date()
        if today != self._today:
            self._today = today
            self._last_rainfall = 0.0

        rain_chance = random.random()
        if rain_chance < 0.08:  # 8% 概率下雨
            data.rainfall = random_range(0.5, 15, decimals=1)
            self._last_rainfall += data.rainfall
            self._last_rain_date = datetime.now()
        elif rain_chance < 0.12:  # 微量
            data.rainfall = random_range(0.1, 0.5, decimals=1)
        else:
            data.rainfall = 0.0

        data.timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        logger.info(f"[气象采集] 温度:{data.temperature}℃ 湿度:{data.humidity}% "
                     f"风速:{data.wind_speed}m/s 降雨:{data.rainfall}mm")
        return data

    def save(self, data: WeatherData, db: Database) -> None:
        ts = data.timestamp
        readings = [
            ("weather", "temperature", data.temperature, "℃", self.location),
            ("weather", "humidity", data.humidity, "%", self.location),
            ("weather", "wind_speed", data.wind_speed, "m/s", self.location),
            ("weather", "wind_direction", data.wind_direction, "°", self.location),
            ("weather", "rainfall", data.rainfall, "mm", self.location),
            ("weather", "pressure", data.pressure, "hPa", self.location),
        ]
        for source, metric, value, unit, loc in readings:
            db.insert_reading(source, metric, value, unit, loc)

    @property
    def last_rain_date(self) -> datetime:
        return self._last_rain_date


class SoilCollector:
    """土壤传感器数据采集器（模拟）"""

    def __init__(self, config: dict):
        cfg = config.get("soil", {})
        self.station_id = cfg.get("station_id", "SS-001")
        self.depth_layers = cfg.get("depth_layers", [5, 15, 30])
        self._last_moistures = {d: random.uniform(20, 50) for d in self.depth_layers}
        self._last_surface_temp = random.uniform(15, 30)

    def _evolve_moisture(self, current: float, depth: int, rainfall: float = 0) -> float:
        """土壤湿度变化：深层更稳定"""
        decay_rate = 0.05 + depth * 0.002
        target = current + rainfall * (5.0 / depth) - decay_rate * 2
        target = max(3, min(95, target))
        new_val = current + (target - current) * 0.1 + random.uniform(-0.5, 0.5)
        return round(max(2, min(98, new_val)), 1)

    def collect(self, rainfall: float = 0, air_temp: float = 20) -> SoilData:
        data = SoilData()
        for depth in self.depth_layers:
            moisture = self._evolve_moisture(self._last_moistures[depth], depth, rainfall)
            self._last_moistures[depth] = moisture
            setattr(data, f"moisture_{depth}cm", moisture)

        data.surface_temp = round(air_temp * 0.8 + random.uniform(-2, 2), 1)
        self._last_surface_temp = data.surface_temp

        data.avg_moisture = round(
            sum(getattr(data, f"moisture_{d}cm") for d in self.depth_layers) / len(self.depth_layers), 1
        )
        data.timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        logger.info(f"[土壤采集] 平均湿度:{data.avg_moisture}% "
                     f"5cm:{data.moisture_5cm}% 15cm:{data.moisture_15cm}% 30cm:{data.moisture_30cm}%")
        return data

    def save(self, data: SoilData, db: Database) -> None:
        readings = [
            ("soil", "moisture_5cm", data.moisture_5cm, "%"),
            ("soil", "moisture_15cm", data.moisture_15cm, "%"),
            ("soil", "moisture_30cm", data.moisture_30cm, "%"),
            ("soil", "surface_temperature", data.surface_temp, "℃"),
        ]
        for source, metric, value, unit in readings:
            db.insert_reading(source, metric, value, unit)


class VideoCollector:
    """瞭望塔视频数据采集器（模拟图像特征提取）"""

    def __init__(self, config: dict):
        cfg = config.get("detection", {})
        self.smoke_prob = cfg.get("smoke_probability", 0.05)
        self.fire_prob = cfg.get("fire_probability", 0.01)
        self.camera_ids = ["CAM-001", "CAM-002", "CAM-003"]
        self.locations = ["北坡1号塔", "南山2号塔", "西岭3号塔"]

    def collect(self) -> list[dict]:
        """采集各相机图像特征"""
        frames = []
        for cam_id, loc in zip(self.camera_ids, self.locations):
            smoke_conf = 0.0
            fire_conf = 0.0

            # 基于概率模拟检测
            if random.random() < self.smoke_prob:
                smoke_conf = random_range(0.55, 0.95, 2)
            if random.random() < self.fire_prob:
                fire_conf = random_range(0.65, 0.98, 2)

            frame = {
                "camera_id": cam_id,
                "location": loc,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "smoke_confidence": smoke_conf,
                "fire_confidence": fire_conf,
                # 模拟图像特征
                "features": {
                    "brightness_mean": random_range(80, 200, 1),
                    "motion_pixels_pct": random_range(0, 15, 1),
                    "hot_spot_count": random.randint(0, 3) if fire_conf > 0.6 else 0,
                    "smoke_density": round(smoke_conf * random.uniform(0.8, 1.2), 2),
                },
            }
            frames.append(frame)
        return frames


class SensorHub:
    """传感器中枢：统一调度所有采集器"""

    def __init__(self, config: dict):
        self.config = config
        self.db = Database(config.get("system", {}).get("db_path", "./data/forest_fire.db"))
        self.weather = WeatherCollector(config)
        self.soil = SoilCollector(config)
        self.video = VideoCollector(config)
        self._running = False
        self._thread: threading.Thread | None = None
        self._interval = config.get("collection", {}).get("interval_seconds", 5)
        self._weather_data: WeatherData | None = None
        self._soil_data: SoilData | None = None
        self._video_frames: list[dict] = []
        self._collection_count = 0

    def collect_all(self) -> dict:
        """执行一次完整采集"""
        self._collection_count += 1

        weather = self.weather.collect()
        soil = self.soil.collect(rainfall=weather.rainfall, air_temp=weather.temperature)
        frames = self.video.collect()

        self.weather.save(weather, self.db)
        self.soil.save(soil, self.db)

        self._weather_data = weather
        self._soil_data = soil
        self._video_frames = frames

        logger.info(f"[采集完成] 第{self._collection_count}次 | 气象:{weather.temperature}℃ "
                     f"土壤湿度:{soil.avg_moisture}% 视频帧:{len(frames)}路")

        return {
            "weather": weather,
            "soil": soil,
            "video_frames": frames,
            "count": self._collection_count,
        }

    @property
    def weather_data(self) -> WeatherData | None:
        return self._weather_data

    @property
    def soil_data(self) -> SoilData | None:
        return self._soil_data

    @property
    def video_frames(self) -> list[dict]:
        return self._video_frames
