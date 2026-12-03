import nonebot
from nonebot.adapters.onebot.v11 import Adapter

if __name__ == '__main__':
    nonebot.init(host='127.0.0.1', port=8765, driver='~fastapi+~httpx+~websockets', log_level='WARNING')
    nonebot.get_driver().register_adapter(Adapter)
    if nonebot.load_plugin('bridge') is None:
        raise SystemExit('Failed to load the Dot bridge')
    nonebot.run()
