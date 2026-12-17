API reference
=============

Client
------

.. autoclass:: insee.InseeClient
   :members:
   :show-inheritance:
   :exclude-members: distribution, project_url, default_base_url,
      default_timeout, rate_limit, default_rate, throttle_key, retry_policy,
      logger, error_class, key_env, key_params, key_header, key_required,
      missing_key_message, response_encoding, default_cache_ttl,
      force_user_agent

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

.. autofunction:: insee.cli.main

.. autofunction:: insee.cli.cli
