package com.example;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestTemplate;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

@RestController
public class OrderController {

    private static final Logger logger = LoggerFactory.getLogger(OrderController.class);
    private final RestTemplate restTemplate = new RestTemplate();

    @GetMapping("/orders")
    public String getOrders() {
        logger.info("Fetching orders");
        String inventory = restTemplate.getForObject("http://inventory-service:8083/inventory", String.class);
        String users = restTemplate.getForObject("http://user-service:8080/users", String.class);
        return "{\"orders\": [], \"inventory\": " + inventory + ", \"users\": " + users + "}";
    }
}
