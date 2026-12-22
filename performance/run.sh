#!/bin/sh
set -eu
jmeter -n -t /plan/plan.jmx -l /tmp/results.jtl -j /tmp/jmeter.log \
  -Jjmeter.save.saveservice.output_format=csv -Jjmeter.save.saveservice.print_field_names=true \
  -Jjmeter.save.saveservice.timestamp=true -Jjmeter.save.saveservice.time=true \
  -Jjmeter.save.saveservice.label=true -Jjmeter.save.saveservice.response_code=true \
  -Jjmeter.save.saveservice.successful=true
echo VULNEXUS_JTL_BASE64_BEGIN
base64 /tmp/results.jtl
echo VULNEXUS_JTL_BASE64_END
