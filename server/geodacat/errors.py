"""What the user asked for cannot be done. The API answers with the message as it is."""


class Refused(Exception):
    status = 400


class NotThere(Refused):
    status = 404
