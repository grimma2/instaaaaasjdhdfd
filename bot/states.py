from aiogram.fsm.state import State, StatesGroup


class SetupStates(StatesGroup):
    ig_user_id = State()
    fb_page_id = State()
    access_token = State()


class CaptionStates(StatesGroup):
    waiting = State()


class JobStates(StatesGroup):
    waiting_video = State()
    waiting_limit = State()
    waiting_caption = State()
