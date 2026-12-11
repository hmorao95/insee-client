API reference
=============

Client
------

.. autoclass:: insee.InseeClient
   :members:
   :show-inheritance:

.. autodata:: insee.RATE_LIMIT
   :no-value:

StructureSpecificData parsing
-----------------------------

.. automodule:: insee.sdmx_data
   :members: parse_structure_specific, period_start, period_bound, error_message

Exceptions
----------

.. autoexception:: insee.InseeError
   :show-inheritance:

.. autoexception:: insee.InseeHTTPError
   :show-inheritance:

.. autoexception:: insee.RequestTooLargeError
   :show-inheritance:

.. autoexception:: insee.SeriesNotFoundError
   :show-inheritance:

.. autoexception:: insee.BotChallengeError
   :show-inheritance:

Command line
------------

.. autofunction:: insee.__main__.main

.. autofunction:: insee.__main__.cli
