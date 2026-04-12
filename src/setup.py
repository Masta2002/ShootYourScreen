from setuptools import setup
import setup_translate

pkg = 'Extensions.ShootYourScreen'
setup(name='enigma2-plugin-extensions-shootyourscreen',
       version='0.3',
       description='make Screenshots',
       package_dir={pkg: 'ShootYourScreen'},
       packages=[pkg],
       package_data={pkg: ['pic/*.png', '*.png', '*.xml', 'locale/*/LC_MESSAGES/*.mo']},
       cmdclass=setup_translate.cmdclass,  # for translation
      )
