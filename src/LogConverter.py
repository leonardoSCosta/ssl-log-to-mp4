#!/usr/bin/python3.8
import json
import argparse
import time
import moviepy.editor as mpy
import numpy as np
from os.path import isfile, splitext


from LogParser import LogParser, LogData
from DrawSSL import DrawSSL

from aux.RobotBall import Robot, Ball, Position, BLUE_TEAM, YELLOW_TEAM, \
    DISTANCE_THRESHOLD, INF
from aux.utils import red_print, blue_print, green_print, purple_print

DEBUG = False
MAX_ROBOTS = 16


class SpecialBotPosition(Position):
    def __init__(self):
        super().__init__()
        self.t = 0


class LogConverter(object):
    def __init__(self):
        args = self.parse_args()
        self.running = False

        self.log_filename = str(args['log_file'])
        self.log_parser = LogParser(self.log_filename)
        # Init data
        self.ball = Ball()
        self.blue_robots = [Robot(team=BLUE_TEAM, robot_id=i)
                            for i in range(MAX_ROBOTS)]
        self.yellow_robots = [Robot(team=YELLOW_TEAM, robot_id=i)
                              for i in range(MAX_ROBOTS)]
        self.init_drawings()

# =============================================================================

    def parse_args(self):
        arg_parser = argparse.ArgumentParser()
        if DEBUG:
            arg_parser.add_argument('-f', '--log-file', required=False,
                                    help='SSL Log file to be transformed into a mp4',
                                    default='./log.log')
        else:
            arg_parser.add_argument('-f', '--log-file', required=True,
                                    help='SSL Log file to be transformed into a mp4')

        return vars(arg_parser.parse_args())

# =============================================================================

    def init_drawings(self):
        self.draw = DrawSSL()
        self.running = True

# =============================================================================

    def update_vision_data(self, vision_data, geometry_data):

        if geometry_data != None:
            if 'field_size' in geometry_data.keys():
                self.draw.set_field_size(geometry_data['field_size'])

            if 'center_circle' in geometry_data.keys():
                self.draw.set_center_circle_radius(
                    geometry_data['center_circle'])

            if 'right_penalty' in geometry_data.keys():
                self.draw.set_penalty_size(geometry_data['right_penalty'],
                                           'right')
            if 'left_penalty' in geometry_data.keys():
                self.draw.set_penalty_size(geometry_data['left_penalty'],
                                           'left')

        if vision_data != None and len(vision_data) > 0:
            data_keys = list(vision_data.keys())
            if 'ball' in data_keys:
                self.ball.update(pos=vision_data['ball'])
                self.draw.update_ball(self.ball.pos)

            blue_bots = []
            yellow_bots = []
            if 'bots' in data_keys:
                for robot in vision_data['bots']:
                    for r_id in range(MAX_ROBOTS):
                        self.blue_robots[r_id].update(obj=robot['obj'],
                                                      id=robot['id'])

                        self.yellow_robots[r_id].update(obj=robot['obj'],
                                                        id=robot['id'])
                # In case there are no robots in the field, make sure they get
                # their 'in_vision' state updated
                if len(vision_data['bots']) == 0:
                    for r_id in range(MAX_ROBOTS):
                        self.blue_robots[r_id].update(
                            id={'number': r_id, 'color': BLUE_TEAM})
                        self.yellow_robots[r_id].update(
                            id={'number': r_id, 'color': YELLOW_TEAM})

                blue_bots.extend([bot for bot in self.blue_robots
                                  if bot.in_vision()])
                yellow_bots.extend([bot for bot in self.yellow_robots
                                    if bot.in_vision()])

            self.draw.update_robots(blue_bots, BLUE_TEAM)
            self.draw.update_robots(yellow_bots, YELLOW_TEAM)

# =============================================================================

    def update_referee_data(self, referee_data):
        if len(referee_data) > 0:
            self.draw.set_referee_data(referee_data['Command'],
                                       referee_data['Stage'],
                                       referee_data['TeamNames'],
                                       referee_data['TeamScores'],
                                       referee_data['TeamYellowC'],
                                       referee_data['TeamRedC'])

# =============================================================================

    def create_video(self, t):
        timestamp = 0

        log_data = LogData()

        while not log_data.end:
            log_data = self.log_parser.get_log_data()

            if timestamp == 0:
                timestamp = log_data.timestamp

            self.update_vision_data(log_data.detection, log_data.geometry)
            self.update_referee_data(log_data.referee)

            timestamp = log_data.timestamp
            return self.draw.render_field()

# =============================================================================

    def end_program(self):
        self.running = False

# =============================================================================


if __name__ == "__main__":
    converter = LogConverter()
    frame_count, log_duration = converter.log_parser.get_log_duration()
    blue_print(
        f'Log file has {frame_count} frames and has {log_duration} seconds of gameplay')

    field_clip = mpy.VideoClip(converter.create_video, duration=log_duration)
    field_clip.write_videofile(f'{splitext(converter.log_filename)[0]}.mp4',
                               fps=120)

    red_print('\nQuit')
