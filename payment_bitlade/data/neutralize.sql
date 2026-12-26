-- remove the Bitlade credentials from a neutralized database copy
UPDATE payment_provider
   SET bitlade_api_key = NULL,
       bitlade_webhook_secret = NULL;
