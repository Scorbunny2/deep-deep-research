from setuptools import find_packages, setup


setup(
    name="py-deep-research",
    version="0.1.0",
    description="A compact Python refactor of dzhng/deep-research.",
    packages=find_packages(exclude=("tests", "tests.*")),
    python_requires=">=3.10",
    install_requires=[
        "httpx>=0.27.0",
        "openai>=1.70.0",
        "pydantic>=2.7.0",
        "python-dotenv>=1.0.1",
    ],
    entry_points={"console_scripts": ["deep-research=deep_research.cli:main"]},
)
