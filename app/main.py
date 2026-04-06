import logging

from .bot import BotRuntime, build_application
from .config import load_config
from .state import StateStore
from .tmux import Tmux


def main() -> None:
    cfg = load_config()
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format='%(asctime)s %(levelname)s %(name)s: %(message)s',
    )
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)

    store = StateStore(cfg.state_db_path)
    runtime = BotRuntime(config=cfg, store=store, tmux=Tmux(cfg.tmux_bin))

    app = build_application(runtime)
    app.run_polling(allowed_updates=None)


if __name__ == '__main__':
    main()
