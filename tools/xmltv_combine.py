import argparse
import xml.etree.ElementTree as ET
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path


def prepare_channels(source, destination):
    tree = ET.parse(source)
    root = tree.getroot()
    if root.tag != 'channels':
        raise ValueError(f'{source}: expected channels root')

    for channel in root.findall('channel'):
        if not channel.get('xmltv_id'):
            site = channel.get('site')
            site_id = channel.get('site_id')
            if not site or not site_id:
                raise ValueError(f'{source}: channel without site or site_id')
            channel.set('xmltv_id', f'{site}:{site_id}')

    tree.write(destination, encoding='utf-8', xml_declaration=True)


def combine_guides(sources, destination, days=None):
    if days is not None and days < 1:
        raise ValueError('days must be at least 1')
    today = datetime.now(timezone.utc).date()
    cutoff = today + timedelta(days=days) if days is not None else None
    output = ET.Element('tv', {'generator-info-name': 'miEPG es-test'})
    channels = {}
    programmes = []
    seen = set()
    intervals = defaultdict(list)

    for source in sources:
        root = ET.parse(source).getroot()
        source_channels = root.findall('channel')
        source_programmes = root.findall('programme')
        if root.tag != 'tv' or not source_channels or not source_programmes:
            raise ValueError(f'{source}: invalid or empty XMLTV guide')

        source_ids = {channel.get('id') for channel in source_channels}
        if None in source_ids or '' in source_ids:
            raise ValueError(f'{source}: channel without id')
        for channel in source_channels:
            channels.setdefault(channel.get('id'), channel)

        duplicates = 0
        overlaps = 0
        outside_range = 0
        in_range = 0
        for programme in source_programmes:
            channel_id = programme.get('channel')
            if channel_id not in source_ids:
                raise ValueError(f'{source}: programme with unknown channel {channel_id}')
            start = programme.get('start')
            stop = programme.get('stop')
            try:
                start_time = datetime.strptime(start, '%Y%m%d%H%M%S %z').astimezone(timezone.utc)
                stop_time = datetime.strptime(stop, '%Y%m%d%H%M%S %z').astimezone(timezone.utc)
            except (TypeError, ValueError) as error:
                raise ValueError(f'{source}: invalid programme interval {start} - {stop}') from error
            if stop_time <= start_time:
                raise ValueError(f'{source}: invalid programme interval {start} - {stop}')
            if cutoff is not None:
                programme_date = start_time.date()
                if programme_date < today or programme_date >= cutoff:
                    outside_range += 1
                    continue
            in_range += 1
            key = (channel_id, start_time, stop_time)
            if key in seen:
                duplicates += 1
                continue
            channel_intervals = intervals[channel_id]
            position = bisect_left(channel_intervals, (start_time, stop_time))
            if (position and channel_intervals[position - 1][1] > start_time) or (
                position < len(channel_intervals) and channel_intervals[position][0] < stop_time
            ):
                overlaps += 1
                continue
            channel_intervals.insert(position, (start_time, stop_time))
            seen.add(key)
            programmes.append(programme)

        if not in_range:
            raise ValueError(f'{source}: no programmes in the selected date range')
        print(f'{source}: {len(source_channels)} channels, {len(source_programmes)} programmes, {duplicates} duplicates, {overlaps} overlaps, {outside_range} outside range')

    if not programmes:
        raise ValueError('no programmes in the selected date range')
    output.extend(channels.values())
    output.extend(programmes)
    ET.ElementTree(output).write(destination, encoding='utf-8', xml_declaration=True)
    print(f'{destination}: {len(channels)} channels, {len(programmes)} programmes')


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('prepare')
    prepare.add_argument('source', type=Path)
    prepare.add_argument('destination', type=Path)
    combine = commands.add_parser('combine')
    combine.add_argument('--days', type=int)
    combine.add_argument('destination', type=Path)
    combine.add_argument('sources', type=Path, nargs='+')
    args = parser.parse_args()
    if args.command == 'prepare':
        prepare_channels(args.source, args.destination)
    else:
        combine_guides(args.sources, args.destination, args.days)


if __name__ == '__main__':
    main()