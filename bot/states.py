from aiogram.fsm.state import State, StatesGroup


class SetupStates(StatesGroup):
    ig_user_id = State()
    fb_page_id = State()
    ig_username = State()
    access_token = State()


class CaptionStates(StatesGroup):
    waiting = State()


class UsernameStates(StatesGroup):
    waiting = State()


class TokenStates(StatesGroup):
    waiting = State()


class JobStates(StatesGroup):
    waiting_video = State()
    waiting_limit = State()
    waiting_caption = State()
