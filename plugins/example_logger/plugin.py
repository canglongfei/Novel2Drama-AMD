"""示例插件：只做日志，不改变生成行为。"""


def register(api):
    def on_load(payload=None):
        return "example_logger loaded"

    def on_batch_end(payload=None):
        return "example_logger batch end"

    api.register_hook("on_load", on_load)
    api.register_hook("on_batch_end", on_batch_end)
