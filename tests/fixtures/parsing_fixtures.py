"""Manually verified source fixtures for each parsing adapter.

Each constant is paired with explicit expected symbol sets in the adapter tests;
they are realistic source trees, not pre-built ParseResult objects.
"""

from __future__ import annotations

PYTHON_SOURCE = '''"""Demo module."""
import os
from collections import defaultdict as dd
from . import helpers
from .helpers import *

BASE_VALUE = 1


class Base:
    """Base class."""

    def setup(self):
        return os.getcwd()


class Service(Base):
    def run(self):
        def inner(x):
            return helper(x)

        return inner(BASE_VALUE)


def helper(value):
    return dd(list)
'''

PYTHON_SYNTAX_ERROR = "def broken(:\n    pass\n"

PYTHON_EXPECTED_SYMBOLS = {
    "demo",
    "demo.Base",
    "demo.Base.setup",
    "demo.Service",
    "demo.Service.run",
    "demo.Service.run.inner",
    "demo.helper",
}

JAVA_SOURCE = """package com.example.app;

import java.util.List;
import java.util.*;
import static java.lang.Math.PI;

public class Greeter extends Base implements Runnable {
    private final String name;

    public Greeter(String name) { this.name = name; }

    public String greet(String who) { return format(who); }

    private String format(String value) { return "Hi " + value; }

    @Override
    public void run() { greet(name); }
}
"""

JAVA_EXPECTED_SYMBOLS = {
    "com.example.app",
    "com.example.app.Greeter",
    "com.example.app.Greeter.Greeter",
    "com.example.app.Greeter.greet",
    "com.example.app.Greeter.format",
    "com.example.app.Greeter.run",
}

JAVASCRIPT_SOURCE = """import React, { useState as useS } from 'react';
import * as Utils from './utils';
import './polyfill';

class Widget extends Base {
  constructor(props) { super(props); }
  render() { return helper(1); }
}

const helper = (x) => x + 1;
function top() { return new Widget({}); }
"""

JAVASCRIPT_EXPECTED_SYMBOLS = {
    "app",
    "app.Widget",
    "app.Widget.constructor",
    "app.Widget.render",
    "app.helper",
    "app.top",
}

TYPESCRIPT_SOURCE = """interface Shape { area(): number; }
abstract class Base { abstract area(): number; }
enum Color { Red, Green }

class Circle extends Base implements Shape {
  radius: number;
  area(): number { return calculate(this.radius); }
}

function calculate(value: number): number { return value; }
"""

TYPESCRIPT_EXPECTED_SYMBOLS = {
    "shapes",
    "shapes.Shape",
    "shapes.Shape.area",
    "shapes.Base",
    "shapes.Base.area",
    "shapes.Color",
    "shapes.Circle",
    "shapes.Circle.area",
    "shapes.calculate",
}

TSX_SOURCE = """const Title = () => <h1>Hello</h1>;
export function App() { return <Title />; }
"""
