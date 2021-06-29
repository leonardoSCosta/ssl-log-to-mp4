import gzip
import struct
import time
import datetime
import numpy as np
from os import path

import ssl_vision_detection_pb2 as detection
import ssl_vision_geometry_pb2 as geometry
import ssl_wrapper_pb2 as wrapper
import referee_pb2 as referee

from ssl_vision_geometry_pb2 import SSL_GeometryData, SSL_GeometryFieldSize,\
    SSL_FieldCircularArc

from aux.utils import red_print, blue_print, green_print, purple_print
from aux.RobotBall import BLUE_TEAM, YELLOW_TEAM

FILE_FORMAT_SIZE = 16  # 16 bytes = int64 + 2 x int32

MESSAGE_BLANK = 0
MESSAGE_UNKNOWN = 1
MESSAGE_SSL_VISION_2010 = 2
MESSAGE_SSL_REFBOX_2013 = 3
MESSAGE_SSL_VISION_2014 = 4
MESSAGE_SSL_VISION_TRACKER_2020 = 5
MESSAGE_SSL_INDEX_2021 = 6


class LogData(object):
    def __init__(self):
        self.detection = {}
        self.referee = {}
        self.geometry = {}
        self.timestamp = 0
        self.end = False


class LogParser(object):
    def __init__(self, log_filename: str):
        self.log_file = None
        self.log_filename = log_filename
        self.open_log_file()

        self.team_name = {YELLOW_TEAM: 'Unknown', BLUE_TEAM: 'Unknown'}
        self.team_scores = {YELLOW_TEAM: 0, BLUE_TEAM: 0}
        self.team_yellow_cards = {YELLOW_TEAM: 0, BLUE_TEAM: 0}
        self.team_red_cards = {YELLOW_TEAM: 0, BLUE_TEAM: 0}
        self.bytes_read = 0

        self.wrapper_frame = wrapper.SSL_WrapperPacket()
        self.referee_frame = referee.SSL_Referee()

# =============================================================================

    def open_log_file(self):
        if path.isfile(self.log_filename):
            try:
                if path.splitext(self.log_filename)[1] == '.gz':
                    self.log_file = gzip.open(self.log_filename, 'rb')
                else:
                    self.log_file = open(self.log_filename, 'rb')

            except Exception as expt:
                red_print(f'Failed to open log file. Exception = {expt}')
                quit(1)

        if not self.check_log_file():
            quit(1)
        self.log_size = path.getsize(self.log_filename)

# =============================================================================

    def get_log_header(self):
        header = self.log_file.read(12)  # length of 'SSL_LOG_FILE'
        return header

# =============================================================================

    def get_log_version(self):
        version = int.from_bytes(self.log_file.read(4), byteorder="big")
        return version

# =============================================================================

    def get_decoded_msg(self, bin_line):
        # >qii -> format for int64 + int32 + int32 in big-endian
        data = struct.unpack('>qii', bin_line)
        timestamp = datetime.timedelta(seconds=data[0]/1e9).total_seconds()
        msg_type = data[1]
        msg_sz = data[2]
        return timestamp, msg_type, msg_sz

# =============================================================================

    def get_msg_format(self):
        format = self.log_file.read(FILE_FORMAT_SIZE)
        self.bytes_read += 32
        return format

# =============================================================================

    def check_log_file(self) -> bool:
        fileOK = False
        if self.log_file == None:
            red_print('Log file == None')
        else:
            header = self.get_log_header()
            version = self.get_log_version()

            if(header == b'SSL_LOG_FILE'):
                green_print(f'[LOG INFO] Header {header}')
                fileOK = True
            else:
                red_print(
                    f'[LOG ERROR] Wrong file header. Got header = {header}')
                fileOK = False

            if(version == 1):
                green_print(f'[LOG INFO] Version {version}')
                fileOK = True & fileOK
            else:
                red_print(
                    f'[LOG ERROR] Wrong file version. Got version = {version}')
                fileOK = False & fileOK

        return fileOK

# =============================================================================

    def get_log_duration(self) -> (int, float):
        log_data = LogData()
        frame_count = 0
        timestamp = 0
        last_timestamp = 0

        while not log_data.end:
            log_data = self.get_log_data()
            if timestamp == 0:
                timestamp = log_data.timestamp
            if log_data.timestamp > 0:
                last_timestamp = log_data.timestamp

            if len(log_data.detection) > 0:
                frame_count += 1

        self.open_log_file()
        return frame_count, round(last_timestamp - timestamp)

# =============================================================================

    def process_vision_log(self, bin_data) -> bool:
        if bin_data == None:
            return False

        data_ok = False

        if len(bin_data) > 0:
            try:
                self.wrapper_frame.ParseFromString(bin_data)
                data_ok = True

            except Exception as except_type:
                red_print(except_type, type(except_type))

        return data_ok

# =============================================================================

    def process_referee_log(self, bin_data) -> bool:
        data_ok = False

        if len(bin_data) > 0:
            try:
                self.referee_frame.ParseFromString(bin_data)
                data_ok = True
            except Exception as except_type:
                red_print(except_type)

        return data_ok

# =============================================================================

    def detection_frame_to_dict(self, detection_frame: detection.SSL_DetectionFrame) -> dict:
        frame_dict = dict()

        if not isinstance(detection_frame, detection.SSL_DetectionFrame):
            return frame_dict

        ball_pos = [[round(ball.x), round(ball.y), 0]
                    for ball in detection_frame.balls]

        # Use the mean in case there is more than one ball
        if len(ball_pos) > 0:
            mean_pos = np.mean(np.array(ball_pos), axis=0)
            ball_pos = mean_pos.tolist()

        ball = {'pos': ball_pos}

        blue_robots = [{'obj': {'pos': [round(robot.x), round(robot.y), robot.orientation]},
                        'id': {'number': robot.robot_id, 'color': BLUE_TEAM}}
                       for robot in detection_frame.robots_blue]

        yellow_robots = [{'obj': {'pos': [round(robot.x), round(robot.y), robot.orientation]},
                          'id': {'number': robot.robot_id, 'color': YELLOW_TEAM}}
                         for robot in detection_frame.robots_yellow]

        frame_dict['ball'] = ball
        frame_dict['bots'] = blue_robots
        frame_dict['bots'].extend(yellow_robots)

        return frame_dict

    def geometry_frame_to_dict(self, geometry_frame: geometry.SSL_GeometryData) -> dict():
        frame_dict = dict()

        if not isinstance(geometry_frame, geometry.SSL_GeometryData):
            return frame_dict

        if geometry_frame.field.field_length != 0:
            frame_dict['field_size'] = [geometry_frame.field.field_length,
                                        geometry_frame.field.field_width]
            frame_dict['right_penalty'] = [[0, 0], [0, 0], [0, 0], [0, 0]]
            frame_dict['left_penalty'] = [[0, 0], [0, 0], [0, 0], [0, 0]]
            frame_dict['center_circle'] = 0

            for arc in geometry_frame.field.field_arcs:
                if arc.name == 'CenterCircle':
                    frame_dict['center_circle'] = arc.radius

            for line in geometry_frame.field.field_lines:
                if line.name == 'LeftFieldLeftPenaltyStretch':
                    frame_dict['left_penalty'][0] = [line.p1.x, line.p1.y]
                    frame_dict['left_penalty'][1] = [line.p2.x, line.p2.y]
                elif line.name == 'LeftFieldRightPenaltyStretch':
                    frame_dict['left_penalty'][2] = [line.p2.x, line.p2.y]
                    frame_dict['left_penalty'][3] = [line.p1.x, line.p1.y]

                if line.name == 'RightFieldLeftPenaltyStretch':
                    frame_dict['right_penalty'][0] = [line.p1.x, line.p1.y]
                    frame_dict['right_penalty'][1] = [line.p2.x, line.p2.y]
                elif line.name == 'RightFieldRightPenaltyStretch':
                    frame_dict['right_penalty'][2] = [line.p2.x, line.p2.y]
                    frame_dict['right_penalty'][3] = [line.p1.x, line.p1.y]
            return frame_dict
        return None

# =============================================================================

    def get_vision_log_data(self, log_data) -> (dict, dict):
        vis_ok = self.process_vision_log(log_data)

        if vis_ok:
            return (self.detection_frame_to_dict(self.wrapper_frame.detection),
                    self.geometry_frame_to_dict(self.wrapper_frame.geometry))
        return (dict(), dict())

# =============================================================================

    def get_referee_log_data(self, log_data) -> dict:
        ref_ok = self.process_referee_log(log_data)
        ret_val = {}

        if ref_ok:
            self.update_team_data()
            ret_val = {'Command': self.referee_frame.Command.Name(self.referee_frame.command),
                       'Stage': self.referee_frame.Stage.Name(self.referee_frame.stage),
                       'TeamNames': self.team_name,
                       'TeamScores': self.team_scores,
                       'TeamYellowC': self.team_yellow_cards,
                       'TeamRedC': self.team_red_cards}

        return ret_val

# =============================================================================

    def update_team_data(self):
        try:
            name = self.referee_frame.yellow.name
            self.team_name[YELLOW_TEAM] = name
            self.team_scores[YELLOW_TEAM] = self.referee_frame.yellow.score
            self.team_yellow_cards[YELLOW_TEAM] = self.referee_frame.yellow.yellow_cards
            self.team_red_cards[YELLOW_TEAM] = self.referee_frame.yellow.red_cards
        except Exception:
            pass

        try:
            name = self.referee_frame.blue.name
            self.team_name[BLUE_TEAM] = name
            self.team_scores[BLUE_TEAM] = self.referee_frame.blue.score
            self.team_yellow_cards[BLUE_TEAM] = self.referee_frame.blue.yellow_cards
            self.team_red_cards[BLUE_TEAM] = self.referee_frame.blue.red_cards
        except Exception:
            pass

# =============================================================================

    def get_log_data(self) -> LogData:
        log_data = LogData()
        if self.log_file.closed:
            red_print('[LOG ERROR] Log file is closed!')
            return log_data

        format = self.get_msg_format()

        msg_sz = 0
        try:
            log_data.timestamp, msg_type, msg_sz = self.get_decoded_msg(format)
        except:
            pass

        if msg_sz > 0:
            msg_data = self.log_file.read(msg_sz)
            self.bytes_read += msg_sz

            if msg_type == MESSAGE_SSL_REFBOX_2013:
                log_data.referee = self.get_referee_log_data(msg_data)

            elif msg_type == MESSAGE_SSL_VISION_2014:
                log_data.detection, log_data.geometry = \
                    self.get_vision_log_data(msg_data)
        else:
            log_data.end = True
            self.log_file.close()

#          blue_print(f'[LOG INFO] Progress: {self.get_file_progress()}', '\r')
        return log_data
# =============================================================================

    def get_file_progress(self) -> str:
        progress = 100.0 * self.bytes_read/self.log_size
        return '{:.2f} %'.format(progress)
