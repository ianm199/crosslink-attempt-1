import os
import json


def process_data(data):
    return json.dumps(data)


class DataProcessor:
    def __init__(self):
        self.cache = {}

    def transform(self, record):
        return record
