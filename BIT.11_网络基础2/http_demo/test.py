
import math
import random
import sys

import numpy as np
import pygame
from OpenGL.GL import *
from OpenGL.GL.shaders import compileProgram, compileShader
from OpenGL.GLU import *
from pygame.locals import *

# ============================================================
# WINTER MAGIC V3
# Real 3D Christmas Scene + GPU Bloom + Snow + Fireworks + Audio
# ============================================================

pygame.mixer.pre_init(22050, -16, 1, 512)
pygame.init()

WIDTH, HEIGHT = 1440, 900
FPS = 60

pygame.display.set_caption("WINTER MAGIC | REAL 3D CHRISTMAS V3")
pygame.display.set_mode(
    (WIDTH, HEIGHT),
    DOUBLEBUF | OPENGL | RESIZABLE
)

clock = pygame.time.Clock()
quadric = gluNewQuadric()
gluQuadricNormals(quadric, GLU_SMOOTH)

# ============================================================
# 1. ORIGINAL PROCEDURAL MUSIC AND SOUND
# ============================================================

SAMPLE_RATE = 22050
sound_enabled = True


def synth_sound(frequencies, duration, volume=0.15):
    samples = int(SAMPLE_RATE * duration)
    t = np.arange(samples, dtype=np.float32) / SAMPLE_RATE

    wave = np.zeros(samples, dtype=np.float32)

    for freq, start, length, strength in frequencies:
        local = t - start
        mask = (local >= 0) & (local < length)

        envelope = np.zeros(samples, dtype=np.float32)
        envelope[mask] = np.exp(-3.2 * local[mask])

        wave += (
            np.sin(2 * np.pi * freq * np.maximum(local, 0))
            * envelope * strength
        )

    wave = np.clip(wave * volume, -0.95, 0.95)
    pcm = (wave * 32767).astype(np.int16)

    return pygame.mixer.Sound(buffer=pcm.tobytes())


def create_music():
    melody = [
        (659.25, 0.0, 0.48, 0.8),
        (783.99, 0.6, 0.48, 0.8),
        (880.00, 1.2, 0.48, 0.8),
        (783.99, 1.8, 0.48, 0.8),
        (659.25, 2.4, 0.48, 0.8),
        (587.33, 3.0, 0.48, 0.8),
        (523.25, 3.6, 0.48, 0.8),
        (587.33, 4.2, 0.48, 0.8),
        (659.25, 4.8, 0.48, 0.8),
        (783.99, 5.4, 0.48, 0.8),
        (880.00, 6.0, 0.48, 0.8),
        (1046.50, 6.6, 0.9, 0.8),
    ]

    return synth_sound(melody, 8.0, 0.18)


try:
    pygame.mixer.init(
        frequency=SAMPLE_RATE,
        size=-16,
        channels=1,
        buffer=512
    )

    music = create_music()
    bell = synth_sound([(1174.66, 0, 0.65, 1)], 0.8, 0.18)
    fireworks_sound = synth_sound(
        [(90, 0, 0.55, 1), (140, 0.08, 0.35, 0.5)],
        0.7,
        0.22
    )

    music.set_volume(0.20)
    music.play(-1)

except pygame.error:
    sound_enabled = False


def play_sound(sound):
    if sound_enabled:
        sound.play()


# ============================================================
# 2. OPENGL INITIALIZATION
# ============================================================

def resize_window(w, h):
    global WIDTH, HEIGHT

    WIDTH = max(640, w)
    HEIGHT = max(480, h)

    glViewport(0, 0, WIDTH, HEIGHT)

    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()
    gluPerspective(43.0, WIDTH / HEIGHT, 0.1, 100.0)

    glMatrixMode(GL_MODELVIEW)


def init_opengl():
    glEnable(GL_DEPTH_TEST)
    glDepthFunc(GL_LEQUAL)

    glEnable(GL_NORMALIZE)
    glEnable(GL_CULL_FACE)
    glCullFace(GL_BACK)

    glEnable(GL_LIGHTING)
    glEnable(GL_LIGHT0)
    glEnable(GL_COLOR_MATERIAL)

    glColorMaterial(
        GL_FRONT_AND_BACK,
        GL_AMBIENT_AND_DIFFUSE
    )

    glLightfv(
        GL_LIGHT0,
        GL_DIFFUSE,
        (1.0, 0.92, 0.78, 1.0)
    )

    glLightfv(
        GL_LIGHT0,
        GL_SPECULAR,
        (1.0, 1.0, 1.0, 1.0)
    )

    glLightModelfv(
        GL_LIGHT_MODEL_AMBIENT,
        (0.18, 0.18, 0.23, 1.0)
    )

    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    glEnable(GL_POINT_SMOOTH)
    glEnable(GL_LINE_SMOOTH)

    glClearColor(0.003, 0.006, 0.018, 1.0)

    resize_window(WIDTH, HEIGHT)


init_opengl()


# ============================================================
# 3. GPU BLOOM SHADERS
# ============================================================

VERTEX_SHADER = """
#version 120

varying vec2 uv;

void main()
{
    gl_Position = gl_Vertex;
    uv = gl_MultiTexCoord0.xy;
}
"""

BRIGHT_SHADER = """
#version 120

uniform sampler2D image;
varying vec2 uv;

void main()
{
    vec3 c = texture2D(image, uv).rgb;

    float brightness = max(c.r, max(c.g, c.b));
    float contribution = max(brightness - 0.55, 0.0);

    gl_FragColor = vec4(c * contribution, 1.0);
}
"""

BLUR_SHADER = """
#version 120

uniform sampler2D image;
uniform vec2 direction;
uniform vec2 texel;

varying vec2 uv;

void main()
{
    vec3 result = texture2D(image, uv).rgb * 0.227027;

    result += texture2D(
        image, uv + direction * texel * 1.384615
    ).rgb * 0.316216;

    result += texture2D(
        image, uv - direction * texel * 1.384615
    ).rgb * 0.316216;

    result += texture2D(
        image, uv + direction * texel * 3.230769
    ).rgb * 0.070270;

    result += texture2D(
        image, uv - direction * texel * 3.230769
    ).rgb * 0.070270;

    gl_FragColor = vec4(result, 1.0);
}
"""

COMPOSITE_SHADER = """
#version 120

uniform sampler2D scene;
uniform sampler2D bloom;
uniform float strength;
uniform float exposure;

varying vec2 uv;

void main()
{
    vec3 original = texture2D(scene, uv).rgb;
    vec3 glow = texture2D(bloom, uv).rgb;

    vec3 color = original + glow * strength;
    color = vec3(1.0) - exp(-color * exposure);

    gl_FragColor = vec4(color, 1.0);
}
"""


class BloomRenderer:

    def __init__(self, width, height):
        self.width = width
        self.height = height

        self.bright_program = compileProgram(
            compileShader(VERTEX_SHADER, GL_VERTEX_SHADER),
            compileShader(BRIGHT_SHADER, GL_FRAGMENT_SHADER)
        )

        self.blur_program = compileProgram(
            compileShader(VERTEX_SHADER, GL_VERTEX_SHADER),
            compileShader(BLUR_SHADER, GL_FRAGMENT_SHADER)
        )

        self.composite_program = compileProgram(
            compileShader(VERTEX_SHADER, GL_VERTEX_SHADER),
            compileShader(COMPOSITE_SHADER, GL_FRAGMENT_SHADER)
        )

        self.resize(width, height)

    def make_texture(self, w, h):
        tex = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, tex)

        glTexImage2D(
            GL_TEXTURE_2D, 0, GL_RGBA8,
            w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, None
        )

        glTexParameteri(
            GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR
        )
        glTexParameteri(
            GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR
        )
        glTexParameteri(
            GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE
        )
        glTexParameteri(
            GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE
        )

        return tex

    def make_fbo(self, tex):
        fbo = glGenFramebuffers(1)
        glBindFramebuffer(GL_FRAMEBUFFER, fbo)

        glFramebufferTexture2D(
            GL_FRAMEBUFFER,
            GL_COLOR_ATTACHMENT0,
            GL_TEXTURE_2D,
            tex,
            0
        )

        if glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("Framebuffer 创建失败")

        return fbo

    def resize(self, w, h):
        self.width = max(1, w)
        self.height = max(1, h)

        for name in ("scene_tex", "bright_tex", "blur_tex"):
            old = getattr(self, name, None)
            if old:
                if isinstance(old, list):
                    glDeleteTextures(old)
                else:
                    glDeleteTextures([old])

        for name in ("scene_fbo", "bright_fbo", "blur_fbo"):
            old = getattr(self, name, None)
            if old:
                if isinstance(old, list):
                    glDeleteFramebuffers(len(old), old)
                else:
                    glDeleteFramebuffers(1, [old])

        old_depth = getattr(self, "depth_buffer", None)
        if old_depth:
            glDeleteRenderbuffers(1, [old_depth])

        bw = max(1, w // 2)
        bh = max(1, h // 2)

        self.scene_tex = self.make_texture(w, h)
        self.scene_fbo = self.make_fbo(self.scene_tex)

        self.depth_buffer = glGenRenderbuffers(1)
        glBindRenderbuffer(GL_RENDERBUFFER, self.depth_buffer)

        glRenderbufferStorage(
            GL_RENDERBUFFER,
            GL_DEPTH_COMPONENT24,
            w,
            h
        )

        glBindFramebuffer(GL_FRAMEBUFFER, self.scene_fbo)

        glFramebufferRenderbuffer(
            GL_FRAMEBUFFER,
            GL_DEPTH_ATTACHMENT,
            GL_RENDERBUFFER,
            self.depth_buffer
        )

        if glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("场景深度缓冲创建失败")

        self.bright_tex = self.make_texture(bw, bh)
        self.bright_fbo = self.make_fbo(self.bright_tex)

        self.blur_tex = []
        self.blur_fbo = []

        for _ in range(2):
            tex = self.make_texture(bw, bh)
            fbo = self.make_fbo(tex)

            self.blur_tex.append(tex)
            self.blur_fbo.append(fbo)

        glBindFramebuffer(GL_FRAMEBUFFER, 0)

    def quad(self):
        glBegin(GL_QUADS)

        glTexCoord2f(0, 0)
        glVertex2f(-1, -1)

        glTexCoord2f(1, 0)
        glVertex2f(1, -1)

        glTexCoord2f(1, 1)
        glVertex2f(1, 1)

        glTexCoord2f(0, 1)
        glVertex2f(-1, 1)

        glEnd()

    def setup_2d(self, w, h):
        glViewport(0, 0, w, h)

        glMatrixMode(GL_PROJECTION)
        glPushMatrix()
        glLoadIdentity()
        glOrtho(-1, 1, -1, 1, -1, 1)

        glMatrixMode(GL_MODELVIEW)
        glPushMatrix()
        glLoadIdentity()

        glDisable(GL_DEPTH_TEST)
        glDisable(GL_LIGHTING)
        glDisable(GL_BLEND)
        glDisable(GL_CULL_FACE)

    def restore_3d(self):
        glUseProgram(0)

        glMatrixMode(GL_MODELVIEW)
        glPopMatrix()

        glMatrixMode(GL_PROJECTION)
        glPopMatrix()

        glMatrixMode(GL_MODELVIEW)

        glEnable(GL_DEPTH_TEST)
        glEnable(GL_LIGHTING)
        glEnable(GL_BLEND)
        glEnable(GL_CULL_FACE)

    def render(self, strength=1.35, exposure=1.0):
        bw = max(1, self.width // 2)
        bh = max(1, self.height // 2)

        self.setup_2d(bw, bh)

        # 高亮提取
        glBindFramebuffer(GL_FRAMEBUFFER, self.bright_fbo)
        glClear(GL_COLOR_BUFFER_BIT)

        glUseProgram(self.bright_program)

        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.scene_tex)

        glUniform1i(
            glGetUniformLocation(self.bright_program, "image"),
            0
        )

        self.quad()

        # 高斯模糊
        glUseProgram(self.blur_program)

        glUniform1i(
            glGetUniformLocation(self.blur_program, "image"),
            0
        )

        glUniform2f(
            glGetUniformLocation(self.blur_program, "texel"),
            1.0 / bw, 1.0 / bh
        )

        direction_loc = glGetUniformLocation(
            self.blur_program, "direction"
        )

        for _ in range(3):

            glBindFramebuffer(GL_FRAMEBUFFER, self.blur_fbo[0])
            glClear(GL_COLOR_BUFFER_BIT)

            glBindTexture(GL_TEXTURE_2D, self.bright_tex)
            glUniform2f(direction_loc, 1.0, 0.0)
            self.quad()

            glBindFramebuffer(GL_FRAMEBUFFER, self.bright_fbo)
            glClear(GL_COLOR_BUFFER_BIT)

            glBindTexture(GL_TEXTURE_2D, self.blur_tex[0])
            glUniform2f(direction_loc, 0.0, 1.0)
            self.quad()

        # 最终合成
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
        glViewport(0, 0, self.width, self.height)

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        glUseProgram(self.composite_program)

        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.scene_tex)

        glActiveTexture(GL_TEXTURE1)
        glBindTexture(GL_TEXTURE_2D, self.bright_tex)

        glUniform1i(
            glGetUniformLocation(self.composite_program, "scene"),
            0
        )

        glUniform1i(
            glGetUniformLocation(self.composite_program, "bloom"),
            1
        )

        glUniform1f(
            glGetUniformLocation(self.composite_program, "strength"),
            strength
        )

        glUniform1f(
            glGetUniformLocation(self.composite_program, "exposure"),
            exposure
        )

        self.quad()
        self.restore_3d()


bloom = BloomRenderer(WIDTH, HEIGHT)


# ============================================================
# 4. 3D DRAWING HELPERS
# ============================================================

def sphere(pos, radius, color, slices=12, stacks=10):
    glPushMatrix()
    glTranslatef(*pos)
    glColor3f(*color)
    gluSphere(quadric, radius, slices, stacks)
    glPopMatrix()


def cylinder_between(a, b, r1, r2, color):
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    dz = b[2] - a[2]

    length = math.sqrt(dx * dx + dy * dy + dz * dz)

    if length < 0.0001:
        return

    glPushMatrix()
    glTranslatef(*a)

    vx, vy = -dy, dx
    axis_len = math.sqrt(vx * vx + vy * vy)

    if axis_len > 0.0001:
        angle = math.degrees(
            math.acos(max(-1, min(1, dz / length)))
        )
        glRotatef(angle, vx / axis_len, vy / axis_len, 0)

    elif dz < 0:
        glRotatef(180, 1, 0, 0)

    glColor3f(*color)
    gluCylinder(quadric, r1, r2, length, 8, 2)

    glPopMatrix()


def cube(size, color):
    x, y, z = [v / 2 for v in size]

    faces = [
        ((0, 0, 1), [(-x,-y,z),(x,-y,z),(x,y,z),(-x,y,z)]),
        ((0, 0,-1), [(-x,-y,-z),(-x,y,-z),(x,y,-z),(x,-y,-z)]),
        ((-1,0,0), [(-x,-y,-z),(-x,-y,z),(-x,y,z),(-x,y,-z)]),
        ((1,0,0), [(x,-y,-z),(x,y,-z),(x,y,z),(x,-y,z)]),
        ((0,1,0), [(-x,y,-z),(-x,y,z),(x,y,z),(x,y,-z)]),
        ((0,-1,0), [(-x,-y,-z),(x,-y,-z),(x,-y,z),(-x,-y,z)])
    ]

    glColor3f(*color)
    glBegin(GL_QUADS)

    for normal, vertices in faces:
        glNormal3f(*normal)

        for v in vertices:
            glVertex3f(*v)

    glEnd()


# ============================================================
# 5. TREE MODEL
# ============================================================

tree_branches = []
needles = []

for layer in range(10):
    y = -2.15 + layer * 0.43
    radius = 1.72 * (1 - layer / 10.5)

    count = 15 + layer

    for j in range(count):
        angle = math.tau * j / count + random.uniform(-0.12, 0.12)

        length = radius * random.uniform(0.72, 1.0)

        start = (
            0,
            y + random.uniform(-0.1, 0.1),
            0
        )

        end = (
            math.cos(angle) * length,
            y - random.uniform(0.1, 0.35),
            math.sin(angle) * length
        )

        tree_branches.append((
            start, end, random.uniform(0.035, 0.065)
        ))

        for k in range(8):
            f = (k + 1) / 9

            px = start[0] + (end[0] - start[0]) * f
            py = start[1] + (end[1] - start[1]) * f
            pz = start[2] + (end[2] - start[2]) * f

            needles.append((
                px + random.uniform(-0.09, 0.09),
                py + random.uniform(-0.05, 0.05),
                pz + random.uniform(-0.09, 0.09),
                random.uniform(0.075, 0.12),
                random.choice([
                    (0.02, 0.22, 0.055),
                    (0.025, 0.31, 0.075),
                    (0.035, 0.25, 0.045),
                    (0.018, 0.17, 0.04)
                ])
            ))


def draw_needles(x, y, z, size, color):
    # 多方向尖叶，避免球形树冠
    directions = [
        (1, -0.3, 0.2),
        (-1, -0.3, -0.2),
        (0.2, -0.2, 1),
        (-0.2, -0.2, -1),
        (0.65, 0.15, 0.65),
        (-0.65, 0.15, -0.65),
        (0, -1, 0)
    ]

    for dx, dy, dz in directions:
        length = size * random.uniform(1.3, 2.0)

        cylinder_between(
            (x, y, z),
            (
                x + dx * length,
                y + dy * length,
                z + dz * length
            ),
            size * 0.18,
            size * 0.015,
            color
        )


def draw_tree():
    # 树干
    cylinder_between(
        (0, -2.8, 0),
        (0, 2.2, 0),
        0.19, 0.035,
        (0.30, 0.12, 0.035)
    )

    # 主枝
    for a, b, r in tree_branches:
        cylinder_between(
            a, b, r, r * 0.15,
            (0.10, 0.23, 0.065)
        )

    # 针叶
    for x, y, z, size, color in needles:
        draw_needles(x, y, z, size, color)


# ============================================================
# 6. CHRISTMAS LIGHTS
# ============================================================

bulb_colors = [
    (1.0, 0.08, 0.08),
    (1.0, 0.65, 0.08),
    (0.08, 0.42, 1.0),
    (0.85, 0.12, 1.0),
    (0.10, 1.0, 0.35),
    (1.0, 0.85, 0.55)
]

bulbs = []

for i in range(170):
    y = random.uniform(-2.1, 2.05)
    ratio = (2.35 - y) / 4.7
    radius = 1.70 * ratio * random.uniform(0.70, 0.98)
    angle = random.uniform(0, math.tau)

    bulbs.append({
        "pos": (
            math.cos(angle) * radius,
            y,
            math.sin(angle) * radius
        ),
        "color": random.choice(bulb_colors),
        "phase": random.uniform(0, math.tau),
        "size": random.uniform(0.035, 0.065)
    })


def glow_point(pos, color, size):
    glDisable(GL_LIGHTING)
    glDepthMask(GL_FALSE)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE)

    glPointSize(max(2, size * 110))

    glBegin(GL_POINTS)
    glColor4f(*color, 0.9)
    glVertex3f(*pos)
    glEnd()

    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glDepthMask(GL_TRUE)
    glEnable(GL_LIGHTING)


def draw_bulbs(t):
    for b in bulbs:
        pulse = 0.55 + 0.45 * math.sin(
            t * 2.6 + b["phase"]
        )

        color = tuple(c * pulse for c in b["color"])

        sphere(
            b["pos"],
            b["size"],
            color,
            10,
            8
        )

        glow_point(b["pos"], color, b["size"])


# ============================================================
# 7. GOLDEN SPIRAL GARLAND
# ============================================================

def draw_garland(t):
    glDisable(GL_LIGHTING)

    glLineWidth(3.0)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE)

    turns = 7.0

    glBegin(GL_LINE_STRIP)

    for i in range(1300):
        f = i / 1299

        y = 2.15 - f * 4.35
        radius = 1.68 * (1 - f) + 0.035
        angle = f * math.tau * turns + t * 0.22

        pulse = 0.75 + 0.25 * math.sin(t * 2.0 + f * 24)

        glColor4f(
            pulse,
            pulse * 0.65,
            pulse * 0.18,
            0.95
        )

        glVertex3f(
            math.cos(angle) * radius,
            y,
            math.sin(angle) * radius
        )

    glEnd()

    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glEnable(GL_LIGHTING)


# ============================================================
# 8. 3D STAR
# ============================================================

def draw_star(t):
    glPushMatrix()
    glTranslatef(0, 2.45, 0)
    glRotatef(t * 22, 0, 1, 0)

    glDisable(GL_LIGHTING)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE)

    # 正面、背面五角星
    for z in (-0.075, 0.075):
        glBegin(GL_TRIANGLE_FAN)

        glColor4f(1.0, 0.72, 0.12, 1.0)
        glVertex3f(0, 0, z)

        for i in range(11):
            angle = -math.pi / 2 + i * math.pi / 5
            radius = 0.39 if i % 2 == 0 else 0.17

            glVertex3f(
                math.cos(angle) * radius,
                math.sin(angle) * radius,
                z
            )

        glEnd()

    # 外缘
    glLineWidth(4)
    glColor4f(1.0, 0.48, 0.06, 1.0)

    glBegin(GL_LINE_LOOP)

    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        radius = 0.39 if i % 2 == 0 else 0.17

        glVertex3f(
            math.cos(angle) * radius,
            math.sin(angle) * radius,
            0
        )

    glEnd()

    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glEnable(GL_LIGHTING)
    glPopMatrix()

    glow_point(
        (0, 2.45, 0),
        (1.0, 0.68, 0.12),
        0.30
    )


# ============================================================
# 9. GIFTS
# ============================================================

gifts = [
    (-1.45, -2.85, 0.45, 0.65, (0.75, 0.025, 0.055)),
    (1.45, -2.85, 0.30, 0.72, (0.025, 0.12, 0.65)),
    (0.0, -2.90, 0.95, 0.55, (0.45, 0.045, 0.55)),
    (-0.75, -2.87, -0.55, 0.48, (0.025, 0.43, 0.17)),
]


def draw_gift(x, y, z, size, color):
    glPushMatrix()
    glTranslatef(x, y, z)

    # 盒身
    cube((size, size * 0.8, size), color)

    # 竖向丝带
    glPushMatrix()
    glTranslatef(0, 0, size * 0.505)
    cube((size * 0.14, size * 0.8, 0.018), (1.0, 0.72, 0.14))
    glPopMatrix()

    # 顶部丝带
    glPushMatrix()
    glTranslatef(0, size * 0.405, 0)
    cube((size, 0.018, size * 0.14), (1.0, 0.72, 0.14))
    glPopMatrix()

    # 蝴蝶结
    glDisable(GL_LIGHTING)
    glColor3f(1.0, 0.78, 0.2)
    glLineWidth(3)

    for direction in (-1, 1):
        glBegin(GL_LINE_LOOP)

        for i in range(32):
            a = i / 32 * math.tau

            glVertex3f(
                direction * size * 0.14 + math.cos(a) * size * 0.18,
                size * 0.49 + math.sin(a) * size * 0.11,
                size * 0.06
            )

        glEnd()

    glEnable(GL_LIGHTING)

    sphere(
        (0, size * 0.49, size * 0.06),
        size * 0.065,
        (1.0, 0.78, 0.18)
    )

    glPopMatrix()


def draw_gifts():
    for gift in gifts:
        draw_gift(*gift)


# ============================================================
# 10. SNOW GROUND
# ============================================================

def draw_ground():
    glPushMatrix()
    glTranslatef(0, -3.15, 0)
    glRotatef(-90, 1, 0, 0)

    glColor3f(0.65, 0.78, 0.90)
    gluDisk(quadric, 0, 4.5, 120, 4)

    glColor3f(0.82, 0.89, 0.97)
    gluDisk(quadric, 0, 3.7, 120, 4)

    glPopMatrix()


# ============================================================
# 11. 3D SNOW PARTICLES
# ============================================================

snow = []

for i in range(520):
    snow.append([
        random.uniform(-6, 6),
        random.uniform(-3, 7),
        random.uniform(-6, 6),
        random.uniform(0.5, 1.8),
        random.uniform(1.5, 4.5)
    ])


def update_snow(dt):
    for s in snow:
        s[1] -= s[3] * dt
        s[0] += math.sin(s[1] * 1.7) * dt * 0.25

        if s[1] < -3.2:
            s[0] = random.uniform(-6, 6)
            s[1] = random.uniform(5, 8)
            s[2] = random.uniform(-6, 6)


def draw_snow():
    glDisable(GL_LIGHTING)
    glDepthMask(GL_FALSE)

    glPointSize(3)

    glBegin(GL_POINTS)

    for s in snow:
        glColor3f(0.75, 0.87, 1.0)
        glVertex3f(s[0], s[1], s[2])

    glEnd()

    glDepthMask(GL_TRUE)
    glEnable(GL_LIGHTING)


# ============================================================
# 12. FIREWORKS
# ============================================================

rockets = []
particles = []


def launch_rocket():
    rockets.append({
        "pos": [
            random.uniform(-3.8, 3.8),
            -2.8,
            random.uniform(-2.0, 2.0)
        ],
        "target": random.uniform(0.5, 3.5),
        "speed": random.uniform(3.5, 5.0),
        "trail": []
    })


def explode(pos):
    color = random.choice([
        (1.0, 0.12, 0.10),
        (0.12, 0.45, 1.0),
        (1.0, 0.72, 0.10),
        (0.8, 0.12, 1.0),
        (0.1, 1.0, 0.45)
    ])

    for i in range(100):
        a = random.uniform(0, math.tau)
        z = random.uniform(-1, 1)
        r = math.sqrt(1 - z * z)
        speed = random.uniform(1.0, 3.5)

        particles.append({
            "pos": list(pos),
            "vel": [
                math.cos(a) * r * speed,
                z * speed,
                math.sin(a) * r * speed
            ],
            "life": random.uniform(0.8, 1.8),
            "maxlife": 1.8,
            "color": color
        })

    play_sound(fireworks_sound)


def update_fireworks(dt):
    alive_rockets = []

    for r in rockets:
        r["pos"][1] += r["speed"] * dt
        r["trail"].append(list(r["pos"]))

        if len(r["trail"]) > 12:
            r["trail"].pop(0)

        if r["pos"][1] >= r["target"]:
            explode(r["pos"])
        else:
            alive_rockets.append(r)

    rockets[:] = alive_rockets

    alive_particles = []

    for p in particles:
        for i in range(3):
            p["pos"][i] += p["vel"][i] * dt

        p["vel"][1] -= 1.15 * dt
        p["life"] -= dt

        if p["life"] > 0:
            alive_particles.append(p)

    particles[:] = alive_particles


def draw_fireworks():
    glDisable(GL_LIGHTING)
    glDepthMask(GL_FALSE)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE)

    glLineWidth(2)

    for r in rockets:
        glBegin(GL_LINE_STRIP)

        for i, pos in enumerate(r["trail"]):
            alpha = (i + 1) / max(1, len(r["trail"]))
            glColor4f(1.0, 0.65, 0.12, alpha)
            glVertex3f(*pos)

        glEnd()

    glPointSize(5)
    glBegin(GL_POINTS)

    for p in particles:
        alpha = max(0, p["life"] / p["maxlife"])
        glColor4f(*p["color"], alpha)
        glVertex3f(*p["pos"])

    glEnd()

    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glDepthMask(GL_TRUE)
    glEnable(GL_LIGHTING)


# ============================================================
# 13. CAMERA
# ============================================================

camera_angle = 0.0
camera_distance = 8.8
camera_height = 0.55

auto_rotate = True
dragging = False
last_mouse = (0, 0)


def set_camera():
    glMatrixMode(GL_MODELVIEW)
    glLoadIdentity()

    angle = math.radians(camera_angle)

    x = math.sin(angle) * camera_distance
    z = math.cos(angle) * camera_distance

    gluLookAt(
        x, camera_height, z,
        0, -0.25, 0,
        0, 1, 0
    )


# ============================================================
# 14. MAIN LOOP
# ============================================================

running = True

start_time = pygame.time.get_ticks() / 1000
last_rocket = 0
last_bell = 0

while running:

    dt = min(clock.tick(FPS) / 1000.0, 0.035)
    t = pygame.time.get_ticks() / 1000 - start_time

    for event in pygame.event.get():

        if event.type == QUIT:
            running = False

        elif event.type == VIDEORESIZE:
            pygame.display.set_mode(
                (event.w, event.h),
                DOUBLEBUF | OPENGL | RESIZABLE
            )

            resize_window(event.w, event.h)
            bloom.resize(WIDTH, HEIGHT)

        elif event.type == KEYDOWN:

            if event.key == K_ESCAPE:
                running = False

            elif event.key == K_SPACE:
                auto_rotate = not auto_rotate

            elif event.key == K_m:
                sound_enabled = not sound_enabled

                if sound_enabled:
                    music.play(-1)
                else:
                    pygame.mixer.stop()

            elif event.key == K_f:
                launch_rocket()

        elif event.type == MOUSEBUTTONDOWN:

            if event.button == 1:
                dragging = True
                last_mouse = event.pos

            elif event.button == 4:
                camera_distance = max(5.8, camera_distance - 0.5)

            elif event.button == 5:
                camera_distance = min(18.0, camera_distance + 0.5)

        elif event.type == MOUSEBUTTONUP:

            if event.button == 1:
                dragging = False

        elif event.type == MOUSEMOTION and dragging:

            dx = event.pos[0] - last_mouse[0]
            dy = event.pos[1] - last_mouse[1]

            camera_angle += dx * 0.45

            camera_height = max(
                -0.5,
                min(4.0, camera_height - dy * 0.015)
            )

            last_mouse = event.pos

        elif event.type == MOUSEWHEEL:
            camera_distance = max(
                5.8,
                min(18.0, camera_distance - event.y * 0.5)
            )

    if auto_rotate and not dragging:
        camera_angle += dt * 7.0

    update_snow(dt)
    update_fireworks(dt)

    if t - last_rocket > 2.2:
        launch_rocket()
        last_rocket = t

    if t - last_bell > 7.0:
        play_sound(bell)
        last_bell = t

    # --------------------------------------------------------
    # PHASE A: 3D SCENE TO OFFSCREEN FRAMEBUFFER
    # --------------------------------------------------------

    glBindFramebuffer(GL_FRAMEBUFFER, bloom.scene_fbo)

    glViewport(0, 0, WIDTH, HEIGHT)

    glEnable(GL_DEPTH_TEST)
    glDepthMask(GL_TRUE)

    glClearColor(0.003, 0.006, 0.018, 1.0)
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

    set_camera()

    glLightfv(
        GL_LIGHT0,
        GL_POSITION,
        (4.0, 7.0, 6.0, 1.0)
    )

    draw_ground()
    draw_tree()
    draw_garland(t)
    draw_bulbs(t)
    draw_star(t)
    draw_gifts()
    draw_snow()
    draw_fireworks()

    # --------------------------------------------------------
    # PHASE B: GPU BLOOM POST PROCESSING
    # --------------------------------------------------------

    glBindFramebuffer(GL_FRAMEBUFFER, 0)

    bloom.render(
        strength=1.35,
        exposure=1.0
    )

    pygame.display.flip()


# ============================================================
# 15. CLEANUP
# ============================================================

gluDeleteQuadric(quadric)
pygame.quit()
sys.exit()
