from re import search

from setuptools import setup
import setup_translate

pkg = 'Extensions.ShootYourScreen'
with open('ShootYourScreen/__init__.py', encoding='utf-8') as file:
    version = search(r'__version__ = "([^"]+)"', file.read()).group(1)

setup(name='enigma2-plugin-extensions-shootyourscreen',
       version=version,
       description='make Screenshots',
       package_dir={pkg: 'ShootYourScreen'},
       packages=[pkg],
       package_data={pkg: ['*.png', '*.xml', 'locale/*/LC_MESSAGES/*.mo']},
       cmdclass=setup_translate.cmdclass,  # for translation
      )
