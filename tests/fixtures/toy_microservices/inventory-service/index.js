const express = require('express');
const app = express();

app.get('/inventory', (req, res) => {
    console.log('Fetching inventory');
    res.json({ items: ['widget', 'gadget'] });
});

app.listen(8083, () => {
    console.log('Inventory service running on 8083');
});
