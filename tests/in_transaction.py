"""A store write that takes a session, run in a transaction of its own."""


def in_transaction(conn, write, *args):
    with conn.client.start_session() as session, session.start_transaction():
        return write(conn, *args, session=session)
