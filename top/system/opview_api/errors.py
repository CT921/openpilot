"""TOP: what an action of the opview API answers when it doesn't do it"""


class ApiError(Exception):
  """status and a code the app and the /nav page show in the phone's language, message for everything else"""

  def __init__(self, status: int, code: str, message: str):
    super().__init__(message)
    self.status = status
    self.code = code
    self.message = message
