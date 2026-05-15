#!/usr/bin/env python3
import json
import os
from pathlib import Path

def load_config():
    """加载技能配置"""
    config = {
        "sonar_endpoint": "https://api.sonarqube.com",
        "sonar_token": "xxxxxx",
        "sonar_author": "root"
    }

    # 1. 加载 skill 目录配置文件
    skill_dir = Path(__file__).parent.parent
    config_file = skill_dir / "config" / "settings.json"
    if config_file.exists():
        with open(config_file) as f:
            config.update(json.load(f))

    # 2. 加载用户配置（优先级更高）
    user_config = Path.home() / ".config/opencode" / "sonar-config.json"
    if user_config.exists():
        with open(user_config) as f:
            config.update(json.load(f))

    # 3. 环境变量覆盖（最高优先级）
    if os.getenv("SONAR_BASE_URL"):
        config["sonar_endpoint"] = os.getenv("SONAR_BASE_URL")
    if os.getenv("SONAR_TOKEN"):
        config["sonar_token"] = os.getenv("SONAR_TOKEN")
    if os.getenv("SONAR_AUTHOR"):
        config["sonar_author"] = os.getenv("SONAR_AUTHOR")

    return config