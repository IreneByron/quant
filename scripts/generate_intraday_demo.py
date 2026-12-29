"""Generate two fictional intraday datasets for the same reproducible workflow."""
import argparse
import csv
from datetime import datetime, timedelta
from pathlib import Path
from random import Random


def generate(directory):
    directory.mkdir(parents=True, exist_ok=True)
    markets = (
        ('demo_na', '2024-01-02T09:30:00-05:00', 42),
        ('demo_apac', '2024-01-02T09:00:00+09:00', 43),
    )
    for name, start, seed in markets:
        rng = Random(seed)
        with (directory / (name + '.csv')).open('w', newline='') as target:
            writer = csv.writer(target)
            writer.writerow(['timestamp', 'session', 'last_bar', 'open', 'high', 'low', 'close', 'volume'])
            for offset in range(42):
                session = datetime.fromisoformat(start) + timedelta(days=offset)
                if session.weekday() >= 5:
                    continue
                price = 100.0
                for index in range(48):
                    stamp = session + timedelta(minutes=5 * index)
                    opening = price
                    price = round(opening + rng.uniform(-0.35, 0.36), 4)
                    writer.writerow([stamp.isoformat(), session.date(), int(index == 47),
                                     opening, max(opening, price), min(opening, price),
                                     price, rng.randint(1000, 10000)])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    generate(parser.parse_args().directory)
