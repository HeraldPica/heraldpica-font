# HeraldPica Font

Measure Unicode coverage, identify glyph gaps and estimate the number of font volumes needed for a repertoire.

The configuration files define the Unicode ranges and volume plan. Supply fonts you have permission to use. No font binaries are included.

## Local checks

Use Python 3.11 in a virtual environment. Install the dependencies listed in requirements-dev.txt.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q tests
```

These checks exercise software behavior. They do not establish production performance.

## License

[Apache License 2.0](LICENSE) applies to the code. External resources are subject to their own terms.

[Explore HeraldPica](https://github.com/HeraldPica/heraldpica)
